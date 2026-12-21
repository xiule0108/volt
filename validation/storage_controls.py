"""Matched 168-hour rolling cutoffs; fixture with real curtailment; rejection checks."""
from storage_cases import *
from volt_storage import _coeffs,_run_storage
from volt_common import _pipe
def rolling():
    n=model(2,8760,'year')
    tic=time.perf_counter()
    costs=[];soc=[];prev=10.
    for i in range(0,8760,168):
        length=min(168,8760-i)
        sub=network(length,True)
        sub.loads_t.p_set.loc[:,'city']=n.loads_t.p_set.city.iloc[i:i+length].values
        sub.generators_t.marginal_cost=n.generators_t.marginal_cost.iloc[i:i+length].set_axis(sub.snapshots)
        sub.storage_units.loc['battery','state_of_charge_initial']=prev
        r,_=optimize_ref(sub)
        costs.append(r['cost']);prev=float(r['soc'].values[-1,0]);soc.extend(r['soc'].values[:,0])
    sec=time.perf_counter()-tic
    x=pd.read_csv(OUT/'rolling.csv.gz')
    result=[json.loads(r) for r in Path('evidence/storage.jsonl').read_text().splitlines() if json.loads(r)['task']=='rolling'][0]
    delta=peak(x.battery.to_numpy()-soc)
    assert delta<1e-7 and abs(sum(costs)-result['rolled'])<.001
    pd.DataFrame(dict(volt=x.battery,pypsa=soc)).to_csv(OUT/'rolling-pair.csv.gz',index=False)
    emit(task='rolling_original',windows=len(costs),hours=len(soc),total=sum(costs),seconds=sec,delta_mwh=delta,window_costs=costs)
def curtail():
    n=model(2,24,'empty')
    n.add('Generator','w1',bus='load',p_nom=180.,p_max_pu=np.clip(np.sin(np.arange(24)*np.pi/24),0.,1.),control='PQ',marginal_cost=-1.)
    v=n.copy()
    r,_=optimize_ref(n);a=dispatch(v)
    curtailed=[float((n.generators_t.p_max_pu.w1*180-d['generation'].w1).sum()) for d in (r,a)]
    diff=abs(r['cost']-a['cost'])
    assert diff<1e-6 and min(curtailed)>1 and abs(curtailed[0]-curtailed[1])<1e-6
    emit(task='wind',mwh=curtailed,cost_diff=diff,soc_diff=peak(r['soc']-a['soc']))
def guards():
    n=model(2,24,'cycle')
    d=_coeffs(n,n.snapshots)
    d.update(assets=n.storage_units.index,snapshots=n.snapshots)
    a=dispatch(n)
    for when,field,delta in [(5,'soc',.13),(0,'discharge',.1),(8,'charge',11)]:
        bad={k:a[k].values.copy() for k in ('charge','discharge','soc')}
        bad[field][when,0]+=delta
        try:_run_storage(d,CMD0,d['init'],[bad[k] for k in ('charge','discharge','soc')])
        except ArithmeticError as ex:emit(task='tampered',step=when,field=field,diagnosis=str(ex))
        else:raise AssertionError("accepted storage mutation")
    for bad in ('ramp_limit_up','p_nom_extendable','committable','p_set'):
        n=model(2,24,'empty')
        n.generators.loc['cheap',bad]=True if bad in ('p_nom_extendable','committable') else .5
        try:dispatch(n)
        except ValueError as err:emit(task='rejected',field=bad,error=str(err))
        else:raise AssertionError('unsupported coupling '+bad)
if __name__=='__main__':
    guards();curtail();rolling()
