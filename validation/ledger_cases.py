import numpy as np, json,time,traceback,hashlib,sys
import pandapower as pp, pandapower.networks as nw
from pathlib import Path
from volt_pandapower import pandapower_study
import pandas as pd
CASES='case9 case14 case30 case57 case118 case300 case1354pegase case2869pegase case9241pegase create_cigre_network_mv simple_four_bus_system mv_oberrhein'.split()
def native(n,tolerance=1e-9):
    pp.runpp(n,init='dc' if len(n.trafo) and abs(n.trafo.shift_degree).max()>90 else 'flat',trafo_model='pi',trafo_loading='power',calculate_voltage_angles=True,numba=True,
            tolerance_mva=tolerance,max_iteration=40,algorithm='nr',voltage_depend_loads=False,lightsim2grid=False)
    assert n.converged

def compare(n):
    b=n.res_volt_bus.loc[n.res_bus.vm_pu.dropna().index]
    r=n.res_bus.loc[b.index]
    e=n.res_volt_equipment
    def mx(a):
        a=np.asarray(a,float)
        assert np.isfinite(a).all()
        return float(np.max(np.abs(a),initial=0.))
    dv=mx(b.vm_pu-r.vm_pu); da=mx((b.va_deg-r.va_degree+180)%360-180)
    devices=0;ka=pct=0.
    for tab in ('line','trafo','trafo3w'):
        t=n['res_'+tab]
        if not len(t):continue
        t=t.loc[(n[tab].in_service)&(t.loading_percent.notna())]
        a=e[e.element==tab]
        if not len(t):continue
        if tab=='trafo3w':v=a.groupby('original_id').loading_percent.max().loc[t.index]
        else:
            a=a.set_index('original_id').loc[t.index]
            v=a.loading_percent
            if tab=='line':
                ka=max(ka,mx(a.from_ka-t.i_from_ka),mx(a.to_ka-t.i_to_ka))
        pct=max(pct,mx(t.loading_percent-v));devices+=len(t)
    return dict(buses=len(b),devices=devices,vm=dv,deg=da,ka=ka,pct=pct,passed=max(dv,da)<1e-7 and max(ka,pct)<1e-6)

def run(name):
    n=getattr(nw,name)()
    eq=name in ('case118','case300','case9241pegase')
    tic=time.perf_counter()
    r=pandapower_study(n,equivalent=eq)
    elapsed=time.perf_counter()-tic
    if not r.get('converged',True):raise ValueError(str(r)[:350])
    tic=time.perf_counter();native(n);refs=time.perf_counter()-tic
    comp=compare(n)
    df=n.res_volt_bus[['vm_pu','va_deg']].join(n.res_bus[['vm_pu','va_degree']],rsuffix='_pp')
    df.to_csv('evidence/ledger/'+name+'.csv.gz',compression={'method':'gzip','mtime':0})
    if len(n.res_volt_equipment):n.res_volt_equipment.to_csv('evidence/ledger/'+name+'-devices.csv.gz',compression={'method':'gzip','mtime':0})
    a=dict(name=name,pp=pp.__version__,mode=r['mode'],signed=eq,angle=r.get('reference_angle_deg'),result=r.get('status'),limits=r['limits_pass'],
           elapsed_s=elapsed,reference_s=refs,**comp)
    if r.get('status')=='LIMITS_INCOMPLETE':
        assert r['limits_pass'] is None
        z=pandapower_study(n,voltage_limits=(.95,1.05))
        a['operator_limits']=[.95,1.05];a['operator_result']=z['status'];a['operator_violations']=len(z['violations'])
        assert z['limits_pass'] is not None and compare(n)['passed']
    return a

if __name__=='__main__':
    Path('evidence/ledger').mkdir(exist_ok=True)
    for name in sys.argv[1:] or CASES:
        try:a=run(name)
        except Exception as e:traceback.print_exc();a=dict(name=name,passed=False,error=str(e)[:310])
        print(json.dumps(a),flush=True)
