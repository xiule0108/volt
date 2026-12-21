"""Frozen topology study. Time new solves including full labelled table creation.
Each profile has an independently rebuilt reference and a recycled PP control.
"""
import json,time,os
import pandas as pd
import numpy as np
import pandapower as pp
import pandapower.networks as nw
from ledger_cases import native,compare
from volt_distribution import prepare_distribution
from volt_pandapower import pandapower_study
clock=time.perf_counter_ns
def emit(**kw):print(json.dumps(kw,allow_nan=False),flush=True)
def tables(net,r):
    net['res_volt_bus']=pd.DataFrame(r['buses']).set_index('original_bus')
    net['res_volt_equipment']=pd.DataFrame(r['equipment'])
def test(name):
    create=getattr(nw,name)
    base=create();fresh=create();reuse=create();single=create()
    original=base.load.scaling.copy()
    native(reuse)
    start=clock();run=prepare_distribution(base);setup=clock()-start
    # A snapshot belongs to its own topology and input version.
    check=run()
    assert check['status']=='LIMITS_INCOMPLETE' and check['limits_pass'] is None
    base.load['scaling']=0.;base.line['in_service']=False
    assert check==run()
    check['unsupplied'].append(-999);check['buses'].clear()
    assert run()['buses'] and -999 not in run()['unsupplied']
    for x in [float('nan'),-1.,float('inf')]:
        try:run(x)
        except ValueError:pass
        else:raise AssertionError('invalid scale')
    emit(task='setup',name=name,setup_ns=setup,snapshot=True,invalid=3)
    def full(m):
        fresh.load['scaling']=original*m
        native(fresh)
    def recycled(m):
        reuse.load['scaling']=original*m
        pp.runpp(reuse,init='results',recycle={'bus_pq':True,'trafo':False,'gen':False},numba=True,
                 calculate_voltage_angles=True,trafo_model='pi',trafo_loading='power',
                 max_iteration=40,tolerance_mva=1e-9,voltage_depend_loads=False,lightsim2grid=False)
        assert reuse.converged
    def frozen(m):
        r=run(m)
        tables(base,r)
        assert r['limits_pass'] is None and r['status']=='LIMITS_INCOMPLETE'
    def direct(m):
        single.load['scaling']=original*m
        assert pandapower_study(single)['status']=='LIMITS_INCOMPLETE'
    steps=6 if os.getenv('SMOKE') else 24
    count=1 if os.getenv('SMOKE') else 5
    profile=.9+.12*np.sin(np.arange(steps)*2*np.pi/steps)
    for j in range(-1,count):
        for i,factor in enumerate([1.] if j<0 else profile):
            order=[full,recycled,frozen,direct]
            if (j+i)%2:order.reverse()
            ns={}
            for fn in order:
                t=clock();fn(factor);ns[fn.__name__]=clock()-t
            checks={}
            for net,k in [(base,'frozen'),(single,'single')]:
                fresh['res_volt_bus']=net.res_volt_bus
                fresh['res_volt_equipment']=net.res_volt_equipment
                checks[k]=compare(fresh)
            reuse['res_volt_bus']=base.res_volt_bus
            reuse['res_volt_equipment']=base.res_volt_equipment
            checks['recycled']=compare(reuse)
            assert all(a['passed'] for a in checks.values()),checks
            emit(task='warmup' if j<0 else 'pair',name=name,index=j,hour=i,factor=float(factor),order=list(ns),ns=ns,checks=checks)
for name in ('simple_four_bus_system','create_cigre_network_mv','mv_oberrhein'):test(name)
