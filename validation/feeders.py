"""Three-way measurements. All copies and result comparisons lie outside the clock."""
import copy, itertools, json, os, sys, time
from pathlib import Path
import numpy as np
import pandapower.networks as nw
from ledger_cases import native, compare, CASES
from volt_pandapower import pandapower_study
import volt_distribution as new
import volt_feeders as direct

clock=time.perf_counter_ns
cases=CASES[-3:]


def emit(**row):
    print(json.dumps(row,allow_nan=False),flush=True)


def compare_all(n):
    d=compare(n)
    assert d['passed'],d
    rows=n.res_volt_equipment
    errs=[]
    for tab,keys in [('line',('from','to')),('trafo',('hv','lv'))]:
        src=n['res_'+tab]
        a=rows[rows.element==tab].set_index('original_id')
        assert set(a.index)==set(src.index) and a.index.is_unique
        a=a.loc[src.index]
        for src_key,side in zip(keys,['from','to']):
            errs.append(float(np.max(abs(a[side+'_ka']-src['i_'+src_key+'_ka']))))
            sm=np.hypot(src['p_'+src_key+'_mw'],src['q_'+src_key+'_mvar'])
            errs.append(float(np.max(abs(a[side+'_mva']-sm))))
    d['all_ka']=max(errs[::2])
    d['all_mva']=max(errs[1::2])
    assert np.isfinite(errs).all() and max(errs)<1e-6,d
    return d


def bench(name,old):
    # Both versions use the exact same public adapter entry. Swap the imported
    # module before the timer starts. The RC5 and RC6 public entry files match.
    base=getattr(nw,name)()
    old_bin=os.environ['VOLT_RC5']
    new_bin=os.environ['VOLT_STUDY']
    perms=list(itertools.permutations(('pp','rc5','rc6')))
    for variant in ['original','edited']:
        for i in range(-1,18):
            n=copy.deepcopy(base)
            scale=1. if variant=='original' else .84+.01*(i+1)
            if variant=='edited':
                n.load['scaling']*=scale
                n.line.loc[n.line.index[0],'length_km']*=1+.0001*(i+1)
            nets={key:copy.deepcopy(n) for key in perms[0]}
            tol=1e-9 if variant=='original' else 1e-10
            times={}
            outputs={}
            order=perms[i%6]
            for key in order:
                g=nets[key]
                sys.modules['volt_distribution']=old if key=='rc5' else new
                if key=='pp':
                    tic=clock()
                    native(g,tol)
                else:
                    binary=old_bin if key=='rc5' else new_bin
                    tic=clock()
                    outputs[key]=pandapower_study(g,binary=binary)
                times[key]=clock()-tic
            sys.modules['volt_distribution']=new
            results={}
            for key in ('rc5','rc6'):
                g=nets[key]
                for tab in ('bus','line','trafo'):
                    g['res_'+tab]=nets['pp']['res_'+tab]
                assert outputs[key]['limits_pass'] is None and outputs[key]['status']=='LIMITS_INCOMPLETE'
                assert all(g[tab].equals(n[tab]) for tab in ('bus','line','trafo','switch','ext_grid','load','sgen'))
                results[key]=compare_all(g)
            assert outputs['rc6']['mode']=='DIRECT_FEEDER_VOLT_PF'
            emit(task='fresh',case=name,index=i,variant=variant,scale=scale,pp_mva=tol,order=order,ns=times,checks=results)
    # Instrument separately so the three-way stopwatch above has no profiling hooks.
    for i in range(7):
        for key,mod in [('rc5',old),('rc6',direct)]:
            g=copy.deepcopy(base)
            spans={}
            import importlib
            converter=importlib.import_module('pandapower.converter.pypower.to_ppc')
            def hook(original,tag):
                def measure(*a,**kw):
                    t=clock()
                    value=original(*a,**kw)
                    spans[tag]=spans.get(tag,0)+clock()-t
                    return value
                return measure
            pipe=mod._pipe
            start=old.prepare_distribution
            convert=converter.to_ppc
            mod._pipe=hook(pipe,'subprocess')
            old.prepare_distribution=hook(start,'setup')
            converter.to_ppc=hook(convert,'to_ppc')
            sys.modules['volt_distribution']=old if key=='rc5' else new
            try:
                tic=clock()
                pandapower_study(g,binary=old_bin if key=='rc5' else new_bin)
                spans['total']=clock()-tic
            finally:
                sys.modules['volt_distribution']=new
                mod._pipe=pipe
                old.prepare_distribution=start
                converter.to_ppc=convert
            emit(task='profile',case=name,index=i,key=key,ns=spans)


def controls(name,count=24):
    n=getattr(nw,name)()
    orig=n.load.scaling.copy()
    tap=n.trafo.tap_pos.copy()
    rng=np.random.default_rng(9287)
    for j in range(count):
        n.load['scaling']=orig*rng.uniform(.8,1.08,len(orig))
        n.trafo['tap_pos']=tap+(j%3-1)
        n.ext_grid['va_degree']=np.arange(len(n.ext_grid))*.33+(-3.+.24*j)
        n.line.loc[n.line.index[-1],'max_loading_percent']=.01
        if len(n.sgen):
            n.sgen['scaling']=rng.uniform(.0,.8,len(n.sgen))
        if j%4==0:
            for tab in ('bus','line','trafo','load','sgen','switch'):
                n[tab]=n[tab].iloc[::-1].copy()
        v=pandapower_study(n,voltage_limits=(.98,1.02))
        native(n)
        assert v['mode']=='DIRECT_FEEDER_VOLT_PF' and v['limits_pass'] is not None
        assert set(v['violations'])==({('bus',k) for k,x in n.res_bus.vm_pu.items() if not .98<=x<=1.02}
                | {(tab,k) for tab in ('line','trafo') for k,x in n['res_'+tab].loading_percent.items()
                    if x>(n[tab].at[k,'max_loading_percent'] if 'max_loading_percent' in n[tab] and
                          np.isfinite(n[tab].at[k,'max_loading_percent']) else 100.)})
        emit(task='change',case=name,index=j,**compare_all(n))
    for test in ('line_g','offline','unsupplied','nonideal','zip','nan','bad_ref','limits'):
        g=getattr(nw,name)()
        if test=='line_g':g.line['g_us_per_km']=.2
        if test=='offline':g.load.loc[g.load.index[0],'in_service']=False
        if test=='unsupplied':g.line['in_service']=False
        if test=='nonideal':
            if not len(g.switch):continue
            g.switch.loc[g.switch.index[0],'z_ohm']=1.
        if test=='zip':g.load['const_z_q_percent']=3.
        if test=='nan':g.line.loc[g.line.index[0],'length_km']=np.nan
        if test=='bad_ref':g.load.loc[g.load.index[0],'bus']=9999999
        try:
            v=pandapower_study(g,voltage_limits=(1.1,.9) if test=='limits' else None)
        except (ValueError,ArithmeticError,KeyError,IndexError) as exc:
            assert test not in ('line_g','offline') and g.volt_status=='ERROR'
            assert g.res_volt_bus.empty and g.res_volt_equipment.empty
            emit(task='boundary',case=name,test=test,mode='rejected',detail=str(exc)[:130])
        else:
            assert v['mode']=='PP_CONVERSION_VOLT_PF'
            if test=='unsupplied':
                assert v['unsupplied'] and v['limits_pass'] is None
            else:
                assert test in ('line_g','offline')
                native(g)
                compare_all(g)
            emit(task='boundary',case=name,test=test,mode=v['mode'],status=v['status'])


if __name__=='__main__':
    if not __debug__:raise SystemExit('assertions required')
    if '--controls' in sys.argv:
        for name in cases:controls(name)
    else:
        import rc5_distribution
        for name in cases:bench(name,rc5_distribution)
    emit(task='complete')
