"""Independent lossless dispatch checks across equal bids, near-ties, bounds and shifts."""
import sys,json,math,os,random,subprocess
from pathlib import Path
import numpy as np
from scipy.sparse import csr_matrix,diags
from scipy.sparse.linalg import spsolve
from volt_common import invoke_many,BINARY
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/"study"))
from reference import literal
def emit(**values):print(json.dumps(values,allow_nan=False),flush=True)
def check(d,v,slope):
    assert v["converged"],v
    n=len(d["bus"])
    ids={int(b[0]):k for k,b in enumerate(d["bus"])}
    g=np.array(d["gen"]); cost=np.array(d["gencost"])
    sel=np.flatnonzero(g[:,7]>0)
    assert [x["id"] for x in v["generators"]]==(sel+1).tolist()
    supply=np.array([r["mw"] for r in v["generators"]])
    lo=g[sel,9]; hi=g[sel,8]
    assert np.all(supply>=lo-1e-6) and np.all(supply<=hi+1e-6)
    base=d["baseMVA"]; bus=np.array(d["bus"])
    p=-bus[:,2]-bus[:,4]
    expected=-p.sum()*slope+cost[sel,-1].sum()
    np.add.at(p,[ids[i] for i in g[sel,0]],supply)
    b=np.asarray(d["branch"],float)
    active=np.flatnonzero(b[:,10]>0)
    assert [r["branch"] for r in v["branches"]]==(active+1).tolist()
    b=b[active]
    rate=b[:,5]
    m=len(b); rows=np.arange(m)
    f,t=([ids[i] for i in b[:,k]] for k in (0,1))
    incidence=csr_matrix((np.r_[np.ones(m),-np.ones(m)],(np.r_[rows,rows],np.r_[f,t])),shape=(m,n))
    w=base/(b[:,3]*np.where(b[:,8]==0.,1.,b[:,8]))
    angle=np.deg2rad(b[:,9])
    A=incidence.T@diags(w)@incidence
    rhs=p+incidence.T@(w*angle)
    mask=bus[:,1]!=3
    x=np.zeros(n)
    x[mask]=spsolve(A[mask,:][:,mask],rhs[mask])
    span=incidence@x
    flow=w*(span-angle)
    ext=np.array([[q["from_mw"],q["to_mw"]] for q in v["branches"]])
    df=float(abs(ext-np.column_stack((flow,-flow))).max())
    delta=float(abs(incidence.T@ext[:,0]-p).max()/base)
    assert df<1e-5 and delta<1e-8 and np.all(abs(flow[rate>0])<=rate[rate>0]+1e-5),(df,delta)
    specified=(b[:,11]!=0)|(b[:,12]!=0)
    low=specified&(b[:,11]>-360)
    high=specified&(b[:,12]<360)
    assert np.all(np.rad2deg(span[low])>=b[low,11]-1e-7)
    assert np.all(np.rad2deg(span[high])<=b[high,12]+1e-7)
    price=float(abs(np.array(v["prices_per_mwh"])[:,1]-slope).max())
    error=float(abs(v["cost_per_hour"]-expected))
    assert price<1e-3 and error<1e-3 and max(v[k] for k in ("primal_pu","stationarity_scaled","complementarity_scaled"))<1e-10
    return dict(cost=error,price=price,balance=delta,flow=df)
def make(k,rng):
    a=101;b=781
    p=rng.uniform(35,78)
    cap=rng.uniform(15,27) if k%2 else 120
    slope=rng.choice([-25.,0.,1.,107.,198.7])
    shift=rng.uniform(-4,4)
    tap=rng.uniform(.95,1.05)
    shunt=rng.uniform(.1,.9)
    # Tight phase-angle bound forces a feasible interior-method fallback.
    if k%17==0:shift=0;cap=120
    rows=[[a,3,0,0,0,0,1,1,0,110,1,1.1,.9],[b,1,p,0,shunt,0,1,1,0,110,1,1.1,.9]]
    gen=[[a,p+shunt,0,80,-80,1,100,1,100,0],[b,0,0,80,-80,1,100,1,100,0],
         [a,0,0,10,-10,1,100,0,10,0]]
    branch=[[a,b,.01,.1,0,cap,0,0,tap,shift,1,-90,1 if k%17==0 else 90]]
    return dict(version="2",baseMVA=100,bus=rows,branch=branch,gen=gen,
        gencost=[[2,0,0,3,0,slope,7],[2,0,0,3,0,slope,-3],[2,0,0,3,0,999,1]]),slope

def run():
    rng=random.Random(514233)
    cases=[make(i,rng) for i in range(512)]
    rows=invoke_many(((i,d) for i,(d,slope) in enumerate(cases)),"dcopf")
    for (i,v),(d,slope) in zip(rows,cases,strict=True):
        assert v["method"]=="UNIFORM_LINEAR_KKT" and v["allocation"]=="MIN_SQUARED_PG_CHANGE",(i,v)
        # On this two-bus network P1 is the only line flow. The projection
        # of the input plan clips that flow to its thermal and angle bounds.
        line=d['branch'][0]
        upper=min(line[5],np.deg2rad(line[12]-line[9])*d['baseMVA']/(line[3]*line[8]))
        expect=min(d["gen"][0][1],upper)
        error=abs(v['generators'][0]['mw']-expect)
        assert error<1e-4 and v["tie_residual_scaled"]<1e-10,(i,error,v)
        emit(test="uniform",i=i,slope=slope,method=v["method"],solver=v["tie_solver"],delta_mw=error,**check(d,v,slope))
    for i,path in enumerate([root/"tests/cases/case1354pegase.m",root/"out/qualification/case2869pegase.m",
                             root/"out/qualification/case9241pegase.m"]):
        d=literal(path)
        v=json.loads(subprocess.check_output([BINARY,"dcopf",path]))
        assert v["method"]=="UNIFORM_LINEAR_KKT"
        emit(test="large",case=path.stem,solver=v["tie_solver"],change_mw2=v["change_mw2"],iterations=v["tie_iterations"],**check(d,v,1.))
    for kind in ("different","quadratic","insufficient"):
        d,s=make(4,rng)
        if kind=="different":d["gencost"][1][-2]+=2.
        if kind=="quadratic":d["gencost"][1][-3]=.02
        if kind=="insufficient":d["bus"][1][2]=300
        v=next(invoke_many([(kind,d)],"dcopf"))[1]
        assert (v["status"]=="INSUFFICIENT_CAPACITY" if kind=="insufficient" else v["method"]=="INTERIOR_POINT")
        emit(test=kind,status=v["status"])
    emit(complete=True)
if __name__=="__main__":
    if not __debug__:raise RuntimeError("Keep assertions enabled")
    run()
