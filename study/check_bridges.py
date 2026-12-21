"""Exercise only the selected adapter, in its own host environment."""
from pathlib import Path
import json,sys,copy,tempfile
import numpy as np
import pandas as pd
root=Path(__file__).resolve().parent.parent


def check_pp():
    from reference import equipment, run, short, pp
    from volt_common import invoke
    from volt_pandapower import pandapower_study
    d=json.loads((root/"study/examples/substation.json").read_text())
    net=equipment(d)
    net.bus["name"]=["站"+str(i) for i in net.bus.index]
    for name,value in zip(["min_p_mw","max_p_mw","min_q_mvar","max_q_mvar"],d["generators"][0][6:10]):
        net.ext_grid[name]=float(value)
    net.ext_grid["controllable"]=True
    pp.create_poly_cost(net,0,"ext_grid",cp1_eur_per_mw=240,cp2_eur_per_mw2=0.02)
    vm,_=run(net)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"net.json"
        pp.to_json(net,str(path))
        net=pp.from_json(str(path))
    original=net.res_bus.copy(deep=True)
    sv=net.bus.copy(deep=True)
    limits={row[0]:row[4] for row in d["nodes"]}
    for mode in ("inspect","fault","dcopf","opf"):
        a=pandapower_study(net,mode,breaker_ka=limits)
        assert net.res_volt_bus.index.tolist()==net.bus.index.tolist()
        assert net.bus.equals(sv) and net.res_bus.equals(original)
        if mode=="inspect":
            assert np.max(abs(vm[:,0]-net.res_volt_bus.vm_pu.values))<1e-7
            assert net.res_volt_equipment.original_id.tolist()==[31,32,41,51,51,51]
            assert a["limits_pass"]
        if mode=="fault":
            assert a["all_within_limits"]
            assert np.max(abs(net.res_volt_bus.ikss_ka.values-short(equipment(d))))<1e-7
        if mode in ("opf","dcopf"):
            x=invoke(d,mode)
            assert abs(a["cost_per_hour"]-x["cost_per_hour"])<1e-6
            assert np.max(abs(net.res_volt_bus.price_per_mwh.values-np.array(x["prices_per_mwh"])[:,1]))<1e-6
            if mode=="opf": assert net.res_volt_bus.vm_pu.notna().all()
        print(json.dumps(dict(client="pandapower",version=pp.__version__,mode=mode,buses=len(net.bus),status="pass")),flush=True)
    net.switch.at[61,"z_ohm"]=0.01
    try: pandapower_study(net)
    except ValueError as e: assert "switch 61" in str(e)
    else: raise AssertionError("nonideal switch")


def check_matpower():
    from reference import literal
    from volt_matpower import matpower
    case=literal(root/"tests/cases/case9.m")
    orig=copy.deepcopy(case)
    for op in ("solve","dcopf","opf"):
        m=matpower(case,op)
        assert case==orig and m["volt"]["converged"] and len(m["volt_bus"])==9
        if op=="opf": assert abs(m["volt_bus"][1]["lam_p"]-24.7557157)<1e-6
        print(json.dumps(dict(client="MATPOWER numeric tables",mode=op,status="pass")),flush=True)


def check_pypsa():
    import pypsa
    from volt_pypsa import pypsa_study,replay_pypsa
    n=pypsa.Network()
    n.set_snapshots(pd.date_range("2026-01-01",periods=2,freq="h"))
    n.add("Bus","source",v_nom=110,carrier="AC")
    n.add("Bus","load",v_nom=110,carrier="AC")
    n.add("Line","crossing",bus0="source",bus1="load",x=10,r=1,s_nom=40)
    n.add("Generator","cheap",bus="source",p_nom=100,marginal_cost=200,control="Slack")
    n.add("Generator","local",bus="load",p_nom=100,marginal_cost=500,control="PV")
    n.add("Load","city",bus="load",p_set=[60,30])
    t=n.snapshots[0]
    opts=dict(voltage_limits=(0.95,1.05))
    result=pypsa_study(n,t,"dcopf",**opts)
    assert result["buses"].index.tolist()==["source","load"]
    assert n.optimize(solver_name="highs",solver_options={"threads":1},log_to_console=False)[0]=="ok"
    assert np.max(abs(n.buses_t.marginal_price.loc[t]-result["buses"].marginal_price))<1e-5
    assert np.max(abs(n.generators_t.p.loc[t]-result["generators"].p))<1e-5
    print(json.dumps(dict(client="PyPSA",version=pypsa.__version__,mode="dcopf",prices=result["buses"].marginal_price.tolist(),dispatch=result["generators"].p.tolist())),flush=True)
    for key,value in (("p_set",0.),("ramp_limit_up",0.25),("e_sum_max",25.)):
        if key=="e_sum_max":
            n.generators.at["cheap",key]=value
        else:
            n.generators_t[key]["cheap"]=[value,np.nan]
        try: pypsa_study(n,t,"dcopf",**opts)
        except ValueError as e: assert "schedule-dependent generator" in str(e)
        else: raise AssertionError(key)
        if key=="e_sum_max":
            n.generators.at["cheap",key]=np.inf
        else:
            del n.generators_t[key]["cheap"]
    print(json.dumps(dict(client="PyPSA",mode="scheduled_limits",guarded=3)),flush=True)
    n.add("StorageUnit","battery",bus="load",p_nom=10,max_hours=1,state_of_charge_initial=10,
          efficiency_store=1,efficiency_dispatch=1,cyclic_state_of_charge=False)
    assert n.optimize(solver_name="highs",solver_options={"threads":1},log_to_console=False)[0]=="ok"
    try: pypsa_study(n,t,"dcopf",**opts)
    except ValueError as e: assert "intertemporal" in str(e)
    else: raise AssertionError("storage silently dropped")
    original=n.generators_t.p.copy()
    dispatch=n.storage_units_t.p.copy()
    result=replay_pypsa(n,**opts)
    assert len(result)==2 and result.min_vm.notna().all() and result.index.equals(n.snapshots)
    assert n.generators_t.p.equals(original) and n.storage_units_t.p.equals(dispatch)
    assert abs(dispatch.at[t,"battery"]-10)<1e-6
    assert result.supplied_limits_pass.tolist()==[False,True]
    assert result.max_loading.iloc[0]>result.max_loading.iloc[1]
    print(json.dumps(dict(client="PyPSA",mode="storage_replay",snapshots=len(result),battery_mw=dispatch.battery.tolist(),status=result.status.tolist(),max_loading=result.max_loading.tolist(),violations=result.violations.tolist())),flush=True)


if __name__=="__main__":
    if not __debug__: raise RuntimeError("assertions required")
    if len(sys.argv)==3:
        package=Path(sys.argv[2]).resolve(strict=True)
        sys.path.insert(0,str(package))
        from volt_common import BINARY
        assert BINARY == package/"volt"
        import importlib.util
        host={"pp":"pandapower"}.get(sys.argv[1],sys.argv[1])
        assert Path(importlib.util.find_spec("volt_"+host).origin).parent == package
    {"pp":check_pp,"pypsa":check_pypsa,"matpower":check_matpower}[sys.argv[1]]()
