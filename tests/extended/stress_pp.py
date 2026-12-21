"""Independent randomized in-memory ledger translation and same-label result tests."""
import json,os,sys,struct,random,math,subprocess,tempfile
from pathlib import Path
import numpy as np
import pandapower as pp
from pandapower import networks as nw
from pandapower.toolbox import reindex_buses
from volt_pandapower import pandapower_study,from_pandapower,_translate
from volt_common import BINARY,invoke,_call
from contextlib import contextmanager

def emit(**kw):print(json.dumps(kw,allow_nan=False),flush=True)
def delta(a,b):
    a=np.asarray(a,float); b=np.asarray(b,float)
    assert a.shape==b.shape
    v=float(abs(a-b).max(initial=0))
    assert math.isfinite(v)
    return v

def varied():
    rng=np.random.default_rng(418881)
    for case,count in (("case9",64),("case14",80),("case30",80),("case57",80),("case1354pegase",8),("case2869pegase",8)):
        n=getattr(nw,case)()
        # Relabel non-contiguously and change table order. A failed stale lookup
        # can return good-looking values but the wrong line or bus.
        reindex_buses(n,{k:int(x) for k,x in zip(n.bus.index,rng.permutation(len(n.bus))*3+11)})
        n.line.index=rng.permutation(len(n.line))*7+19
        n.trafo.index=rng.permutation(len(n.trafo))*5+101
        p=n.load.p_mw.copy(); q=n.load.q_mvar.copy()
        for j in range(count):
            n.load.p_mw=p*rng.uniform(.98,1.02,len(p))
            n.load.q_mvar=q*rng.uniform(.97,1.03,len(q))
            n.line["df"]=rng.uniform(.85,1.,len(n.line))
            if j%7==1:
                n.line=n.line.iloc[::-1].copy()
            if j%11==1:
                n.load.loc[n.load.index[0],"in_service"]=False
            elif j%11==2:n.load.loc[n.load.index[0],"in_service"]=True
            pp.runpp(n,init="flat",calculate_voltage_angles=True,numba=True,algorithm="nr",
                     tolerance_mva=1e-10,max_iteration=30,trafo_model="pi",trafo_loading="power",
                     voltage_depend_loads=False,lightsim2grid=False)
            before=n.res_bus.copy()
            v=pandapower_study(n)
            assert v["nominal_mva_check"]["converged"] and n.res_bus.equals(before) and n.res_volt_bus.index.equals(n.bus.index)
            a=n.res_volt_equipment
            line=a[a.kind==1].set_index("original_id").loc[n.line.index]
            trafo=a[a.kind==2].set_index("original_id").loc[n.trafo.index]
            vm=delta(n.res_bus.vm_pu,n.res_volt_bus.vm_pu)
            va=delta(n.res_bus.va_degree,n.res_volt_bus.va_deg)
            load=max(delta(line.loading_percent,n.res_line.loading_percent),
                     delta(trafo.loading_percent,n.res_trafo.loading_percent))
            ka=delta(n.res_line[["i_from_ka","i_to_ka"]],line[["from_ka","to_ka"]])
            labels=set(line.index[line.loading_percent>100])
            assert labels==set(n.res_line.index[n.res_line.loading_percent>100])
            assert max(vm,va)<1e-7 and max(load,ka)<1e-6
            if j in (0,1,count-1):
                d,ids=from_pandapower(n,"inspect")
                text=invoke(d,"inspect")
                assert [r["id"] for r in text["equipment"]]==a.id.tolist()
                assert delta([r["vm_pu"] for r in text["buses"]],n.res_volt_bus.vm_pu)<1e-12
            emit(case=case,index=j,buses=len(n.bus),elements=len(a),vm=vm,deg=va,pct=load,ka=ka,
                 overloaded=len(labels),text_checked=j in (0,1,count-1))

def guards():
    n=nw.case14()
    pandapower_study(n)
    angle=n.res_volt_bus.va_deg.copy()
    n.ext_grid.at[0,"va_degree"]=3.
    pandapower_study(n)
    assert np.max(abs((n.res_volt_bus.va_deg-angle-3+180)%360-180))<1e-8
    n.ext_grid.at[0,"va_degree"]=0.
    for tab,key,value in (("bus","vn_kv",float("inf")),("line","from_bus",12345),
                          ("line","r_ohm_per_km",-1.),("line","g_us_per_km",.1),
                          ("load","const_i_p_percent",2.),("ext_grid","va_degree",float("nan")),
                          ("trafo","df",.8),("trafo","vn_hv_kv",2301.)):
        t=n[tab]; i=t.index[0]
        old=t.at[i,key]
        t.at[i,key]=value
        try:pandapower_study(n)
        except ValueError as e:
            assert f"{tab}[{i}]" in str(e) and key in str(e),(tab,i,key,str(e))
            assert n.volt_status=="ERROR" and n.res_volt_bus.empty and n.res_volt_equipment.empty
            emit(rejected=str(e),stale_results_cleared=True)
        else:raise AssertionError((tab,key))
        t.at[i,key]=old
    pandapower_study(n)
    wire,_=_translate(n,"inspect",packed=True)
    for idx,bad in enumerate([b"",wire[:-1],wire+b"x",wire[:24]+struct.pack("<d",1e15)+wire[32:],
              wire[:24]+struct.pack("<d",.6)+wire[32:],wire[:32]+struct.pack("<d",1)+wire[40:],
              wire[:8]+struct.pack("<d",math.nan)+wire[16:],wire[:8]+struct.pack("<d",0.)+wire[16:],
              struct.pack("<d",22002)+wire[8:]]):
        try:_call(bad,"inspect-packed",BINARY)
        except ValueError as e:
            reason=json.loads(str(e))["error"]
            emit(mutation=idx,code=reason)
        else:raise AssertionError(idx)
if __name__=="__main__":
    if not __debug__:raise RuntimeError("Keep assertions enabled")
    guards()
    varied()
    emit(complete=True)
