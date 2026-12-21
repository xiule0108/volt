"""Compare full and rolling problems. Build both models from unmodified input."""
import json,sys,time,os,logging,resource,warnings,traceback
from pathlib import Path
import numpy as np,pandas as pd,pypsa
from models import network,grid
from volt_replay import Replay
from volt_storage import optimize_storage
from importlib.metadata import version
logging.disable(logging.WARNING)
warnings.filterwarnings("ignore",category=FutureWarning)
CMD=json.loads(os.environ['VOLT_COMMAND']) if 'VOLT_COMMAND' in os.environ else None
CMD0=CMD[:-1] if CMD else None
OUT=Path(os.environ.get("RESULTS","evidence"))/'storage'
OUT.mkdir(exist_ok=True,parents=True)
def emit(**kw):print(json.dumps(kw,allow_nan=False),flush=True)
def peak(v):return float(np.max(np.abs(np.asarray(v)),initial=0))
def model(b,t,kind):
    if b==100:n=grid(t,True)
    else:n=network(t,True)
    if b>100:
        nodes=['tap'+str(i) for i in range(b-2)]
        n.add('Bus',nodes,carrier='AC',v_nom=110.)
        n.add('Line',['spur'+str(i) for i in range(b-2)],bus0='load',bus1=nodes,r=.25,x=2.,s_nom=1.)
        p=.001*(1.5+np.sin(np.arange(t)[:,None]/7.+np.arange(b-2)[None,:]/13.))
        n.add('Load',['shop'+str(i) for i in range(b-2)],bus=nodes,p_set=p)
    if b==2:
        # Strictly varying bids avoid accidental multiple optima in the base model.
        i=np.arange(t);k=n.snapshots
        n.generators_t.marginal_cost=pd.DataFrame({'cheap':200+.02*(i%24),'local':500+.041*(i%24)},index=k)
        if kind=='empty':n.storage_units['state_of_charge_initial']=0.
        if kind=='full':n.storage_units['state_of_charge_initial']=20.
        if kind=='negative':
            n.generators_t.marginal_cost.loc[k[7:12],'cheap']=-3.
        if kind=='cycle':
            n.storage_units['cyclic_state_of_charge']=True;n.storage_units['state_of_charge_initial']=0.
        if kind in ('end','weighted'):
            n.storage_units_t.state_of_charge_set=pd.DataFrame({'battery':[np.nan]*(t-1)+[7.]},index=k)
        if kind=='weighted':
            n.snapshot_weightings['stores']=np.where(i%2==0,.5,1.5)
            n.snapshot_weightings['objective']=n.snapshot_weightings.stores
            n.storage_units['standing_loss']=.003
        if kind=='mesh':
            n.add('Line','spare',bus0='source',bus1='load',x=10.,r=1.,s_nom=15.)
        if kind in ('cross','year'):
            n.loads_t.p_set['city']=np.roll(n.loads_t.p_set.city.values,9)
    if kind=='vary':
        # Change bids only. Distinct hourly marginal costs, unchanged grid and demand.
        q=n.generators.marginal_cost.to_numpy()[None,:]
        i=np.arange(t)[:,None];j=np.arange(q.shape[1])[None,:]
        n.generators_t.marginal_cost=pd.DataFrame(q+.075*i+.00001*j*i,index=n.snapshots,columns=n.generators.index)
    return n
def optimize_ref(n):
    t=time.perf_counter
    kw=dict(solver_name='highs',solver_options={'threads':1,'primal_feasibility_tolerance':1e-8,'dual_feasibility_tolerance':1e-8},log_to_console=False)
    start=t()
    n.optimize.create_model()
    a=t()
    ok=n.optimize.solve_model(**kw)
    b=t()
    if tuple(ok)!=('ok','optimal'):raise ValueError(str(ok))
    r=dict(cost=float(n.objective),generation=n.generators_t.p.copy(),soc=n.storage_units_t.state_of_charge.copy(),
           price=n.buses_t.marginal_price.copy(),power=n.storage_units_t.p.copy(),flow=n.lines_t.p0.copy())
    return r,dict(build_s=a-start,solve_and_assign_s=b-a,copy_s=t()-b)
def dispatch(n):
    return optimize_storage(n,command=CMD0)
def bench(b,t,kind):
    n=model(b,t,kind)
    start=time.perf_counter()
    ref,st=optimize_ref(n)
    rt=time.perf_counter()-start
    orig_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Fresh model has no optimized outputs for the independent solver to consume.
    v=model(b,t,kind)
    start=time.perf_counter();ans=dispatch(v);dt=time.perf_counter()-start
    for key in ('generation','soc','price','flow'):
        assert ans[key].index.equals(ref[key].index) and ans[key].columns.equals(ref[key].columns)
    diff={key:peak(ans[key]-ref[key]) for key in ('soc','price','generation','flow')}
    diff['power']=peak(ans['discharge']-ans['charge']-ref['power'])
    diff['cost_rel']=abs(ans['cost']-ref['cost'])/max(1.,abs(ref['cost']))
    wind=v.generators.index[v.generators.index.str.startswith('w')]
    def curtailed(p):
        if not len(wind):return 0.
        available=v.generators_t.p_max_pu[wind]*v.generators.p_nom[wind]
        return float(((available-p[wind]).sum(axis=1)*v.snapshot_weightings.generators).sum())
    tic=time.perf_counter()
    v.generators_t.p=ans['generation'];v.storage_units_t.p=ans['discharge']-ans['charge']
    with Replay(command=CMD) as w:ac=w.run(v)
    act=time.perf_counter()-tic
    tags=['generation','soc','price','flow']
    rows=pd.concat({prefix+'_'+key:a[key] for prefix,a in [('host',ref),('volt',ans)] for key in tags},axis=1)
    rows.to_csv(OUT/f'{kind}-{b}-{t}.csv.gz',compression={'method':'gzip','mtime':0})
    meta={k:val for k,val in ans.items() if not isinstance(val,pd.DataFrame)}
    status=diff['cost_rel']<1e-8 and all(v<1e-6 for v in ans['errors'].values())
    emit(task='storage',case=kind,buses=b,hours=t,pypsa=pypsa.__version__,highspy=version('highspy'),
         original_s=rt,volt_s=dt,original=st,original_cost=ref['cost'],volt=meta,err=diff,ac_s=act,
         ac_violations=int((~ac.limit_pass).sum()),curtailed_mwh=[curtailed(a['generation']) for a in (ref,ans)],
         ref_rss_raw=orig_rss,combined_rss_raw=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,platform=sys.platform,
         objective_and_feasibility=status,trajectory_match=max(diff[k] for k in ('generation','power','soc','flow'))<1e-6)
    if kind in ('weighted','negative','empty','mesh','cycle'):
        for i in [0,9,17,23]:
            costs=[]
            for delta in [-.001,.001]:
                x=model(b,t,kind)
                x.loads_t.p_set.iat[i,0]+=delta
                costs.append(dispatch(x)['cost'])
            weight=float(n.snapshot_weightings.objective.iloc[i])
            prices=[(ans['cost']-costs[0])/(.001*weight),(costs[1]-ans['cost'])/(.001*weight)]
            reported=[float(a['price'].at[n.snapshots[i],'load']) for a in [ans,ref]]
            emit(task='price',case=kind,step=i,slopes=prices,reported=reported,
                passed=all(min(prices)-.002<=q<=max(prices)+.002 for q in reported))
    if kind=='year':
        tic=time.perf_counter()
        rolling=[];prev=None
        for j in range(0,t,168):
            a=optimize_storage(v,v.snapshots[j:j+168],initial=prev,command=CMD0)
            rolling.append(a);prev=a['soc'].values[-1]
        soc=pd.concat([a['soc'] for a in rolling])
        soc.to_csv(OUT/'rolling.csv.gz')
        emit(task='rolling',window=168,hours=t,windows=len(rolling),seconds=time.perf_counter()-tic,joint=ans['cost'],
             rolled=sum(a['cost'] for a in rolling),soc_gap_mwh=peak(soc-ans['soc']),max_mwh=max(a['errors']['volt_mwh'] for a in rolling))
if __name__=='__main__':
    for arg in sys.argv[1:]:
        b,t,key=arg.split('-')
        try:bench(int(b),int(t),key)
        except Exception as e:
            traceback.print_exc()
            emit(task='failure',case=arg,detail=str(e)[:380])
