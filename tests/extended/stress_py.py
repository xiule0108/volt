"""Full-year meshed AC replay and constrained dispatch with known prices."""
import math,json,os,logging,sys
import numpy as np
import pandas as pd
import pypsa
from volt_pypsa import _run_many,pypsa_batch,replay_pypsa,pypsa_study
from volt_common import BINARY,invoke_many
logging.disable(logging.WARNING)
def log(**kw):print(json.dumps(kw,allow_nan=False),flush=True)
settings=dict(voltage_limits=(.95,1.05))
def market():
    n=pypsa.Network()
    hours=1024
    n.set_snapshots(pd.date_range("2025-10-01",periods=hours,freq="h"))
    n.add("Carrier","AC")
    n.add("Bus",["east","west"],v_nom=110,carrier="AC")
    n.add("Line","L-07",bus0="east",bus1="west",r=.4,x=5.,s_nom=40.)
    n.add("Generator","A-97",bus="east",p_nom=125.,control="Slack",marginal_cost=200.)
    n.add("Generator","B-13",bus="west",p_nom=130.,control="PV",marginal_cost=550.)
    rng=np.random.default_rng(981)
    cheap=rng.uniform(70.,220.,hours)
    expensive=rng.uniform(380.,580.,hours)
    rate=rng.uniform(25.,60.,hours)
    demand=rate+np.where(np.arange(hours)%2==0,rng.uniform(-20.,-2.,hours),rng.uniform(2.,48.,hours))
    n.add("Load","D-17",bus="west",p_set=demand)
    n.generators_t.marginal_cost=pd.DataFrame({"B-13":expensive,"A-97":cheap},index=n.snapshots)
    n.lines_t.s_max_pu=pd.DataFrame({"L-07":rate/40},index=n.snapshots)
    saved=n.generators_t.marginal_cost.copy()
    values=pypsa_batch(n,**settings)
    assert len(values)==hours and n.generators_t.marginal_cost.equals(saved)
    assert n.optimize(solver_name="highs",solver_options={"threads":1},log_to_console=False,
                      include_objective_constant=False)[0]=="ok"
    for k,r in enumerate(values):
        t=n.snapshots[k]
        assert r["volt"]["converged"] and r["snapshot"]==t
        a=min(rate[k],demand[k]); b=demand[k]-a
        cost=a*cheap[k]+b*expensive[k]
        lmp=np.array([cheap[k],expensive[k] if b>0 else cheap[k]])
        l=r["buses"].marginal_price.loc[["east","west"]].values
        p=r["generators"].p.loc[["A-97","B-13"]].values
        lp=n.buses_t.marginal_price.loc[t,["east","west"]].values
        gp=n.generators_t.p.loc[t,["A-97","B-13"]].values
        dc=float(abs(r["volt"]["cost_per_hour"]-cost))
        dl=float(max(abs(l-lmp).max(),abs(lp-lmp).max()))
        dp=float(max(abs(p-[a,b]).max(),abs(gp-[a,b]).max()))
        assert dc<1e-3 and dl<1e-3 and dp<.01 and r["volt"]["balance_check_pu"]<1e-8,(k,dc,dl,dp)
        log(test="dc",hour=k,congestion=bool(b>0),price=dl,mw=dp,cost=dc,balance=r["volt"]["balance_check_pu"])
    chosen=[n.snapshots[j] for j in (129,0,129,127,128,1023)]
    for t,r in zip(chosen,pypsa_batch(n,chosen,**settings),strict=True):
        assert r["snapshot"]==t
        assert r["buses"].equals(values[n.snapshots.get_loc(t)]["buses"])
    n.generators_t.p_set["A-97"]=np.nan
    n.generators_t.p_set.loc[n.snapshots[130],"A-97"]=0.0
    try:pypsa_batch(n,**settings)
    except ValueError as e:
        assert "A-97" in str(e) and str(n.snapshots[130]) in str(e)
        log(test="guard",issue=str(e))
    else:raise AssertionError("binding zero omitted")
    del n.generators_t.p_set["A-97"]
    n.lines_t.s_max_pu.at[n.snapshots[128],"L-07"]=0.
    try:pypsa_batch(n,**settings)
    except ValueError as e:
        assert "L-07" in str(e) and str(n.snapshots[128]) in str(e)
        log(test="guard",issue=str(e))
    else:raise AssertionError("zero line omitted")

def mesh():
    n=pypsa.Network()
    hours=int(os.getenv("MESH_HOURS",8760))
    h=np.arange(hours)[:,None]
    n.set_snapshots(pd.date_range("2025-01-01",periods=hours,freq="h"))
    n.add("Carrier","AC")
    ids=[f"node-{(7*i+1)%24:02d}" for i in range(24)]
    n.add("Bus",ids,v_nom=110,carrier="AC")
    edges=[(i,(i+1)%24) for i in range(24)]+[(i,(i+6)%24) for i in range(0,24,2)]
    labels=[f"circuit-{23+5*k}" for k in range(len(edges))]
    rates=12.+(np.arange(len(edges))%5)
    n.add("Line",labels,bus0=[ids[i] for i,j in edges],bus1=[ids[j] for i,j in edges],
          x=3.,r=.24,b=.000005,s_nom=rates)
    n.add("Generator","central",bus=ids[0],p_nom=260.,control="Slack",p_set=77.,marginal_cost=165.)
    n.add("Generator","solar",bus=ids[13],p_nom=40.,control="PQ",marginal_cost=0.)
    powers=np.maximum(0.,24*np.sin(2*np.pi*(h[:,0]-6)/24))*(.8+.2*np.cos(h[:,0]*2*np.pi/8760))
    n.generators_t.p_set=pd.DataFrame({"solar":powers,"central":np.full(hours,77.)},index=n.snapshots)
    n.generators_t.p=n.generators_t.p_set.copy()
    i=np.arange(1,24)
    demand=3.8+.9*np.cos(2*np.pi*(h+i*.17)/24)+.3*np.sin(2*np.pi*h/168)+.4*np.cos(2*np.pi*h/8760)
    n.add("Load",["d"+str(j) for j in i],bus=ids[1:],p_set=demand,q_set=demand*.26)
    saved=n.generators_t.p.copy()
    result=n.pf(x_tol=1e-6,use_seed=False,distribute_slack=False)
    assert result["converged"].to_numpy().all()
    # Use the original designated power. The slack balances losses in both engines.
    n.generators_t.p=saved.copy()
    vm=n.buses_t.v_mag_pu[ids].values
    va=n.buses_t.v_ang[ids].values*180/math.pi
    lt=n.lines_t
    flow=np.maximum(np.hypot(lt.p0[labels].values,lt.q0[labels].values),
                    np.hypot(lt.p1[labels].values,lt.q1[labels].values))/rates
    r=replay_pypsa(n,**settings)
    assert len(r)==hours and r.index.equals(n.snapshots) and saved.equals(n.generators_t.p)
    for k,(label,row,_) in enumerate(_run_many(n,None,"solve",BINARY,settings)):
        assert row["converged"] and label==n.snapshots[k]
        aa=np.array(row["voltage"])
        assert np.array_equal(aa[:,0],np.arange(1,25))
        dv=float(abs(aa[:,1]-vm[k]).max())
        da=float(abs((aa[:,2]-va[k]+180)%360-180).max())
        dl=float(abs(flow[k].max()-r.max_loading.iat[k]))
        wanted={("THERMAL_MVA",labels[j]) for j in np.where(flow[k]>1.)[0]}
        wanted.update(("LOW_VOLTAGE",ids[j]) for j in np.where(vm[k]<.95)[0])
        wanted.update(("HIGH_VOLTAGE",ids[j]) for j in np.where(vm[k]>1.05)[0])
        observed={(x["code"],x["original_id"]) for x in r.violations.iat[k]}
        assert wanted==observed and bool(r.supplied_limits_pass.iat[k])==(not wanted)
        assert max(dv,da,dl)<1e-7,(k,dv,da,dl)
        log(test="mesh",hour=k,vm=dv,deg=da,loading=dl,events=len(wanted),residual=row["max_mismatch_pu"])
    assert k==hours-1

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Keep assertions enabled")
    if sys.argv[1]=="dc":market()
    elif sys.argv[1]=="mesh":mesh()
    else:raise ValueError(sys.argv[1])
    log(complete=True)
