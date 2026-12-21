"""Native Linux x86_64. Same solved schedule. All pairs include adaptation and table return."""
import sys,time,logging,hashlib,os,json,traceback,platform
from pathlib import Path
import numpy as np,pandas as pd,pypsa
from models import network,grid
from volt_replay import Replay
from importlib.metadata import version
logging.disable(logging.WARNING)
folder=Path(os.environ.get("RESULTS","evidence"))
def emit(**kw):print(json.dumps(kw,allow_nan=False),flush=True)
def reference(n):
    stat=n.pf(x_tol=1e-6,use_seed=False,distribute_slack=False)
    if not stat['converged'].to_numpy().all(): raise ArithmeticError('PyPSA 潮流收敛失败')
    l=n.lines_t
    rating=n.lines.s_nom.to_numpy()
    if len(l.s_max_pu.columns) or (n.lines.s_max_pu!=1.).any():
        rating=rating*n.get_switchable_as_dense("Line","s_max_pu").to_numpy()
    flow=np.maximum(np.hypot(l.p0.values,l.q0.values),np.hypot(l.p1.values,l.q1.values))/rating
    vm=n.buses_t.v_mag_pu.values
    good=(vm.min(axis=1)>=.95)&(vm.max(axis=1)<=1.05)&(flow.max(axis=1)<=1)
    events=[[] for _ in range(len(vm))]
    names=n.lines.index.tolist()
    for i,j in zip(*np.where(flow>1)): events[i].append(names[j])
    return pd.DataFrame(dict(min_vm=vm.min(axis=1),max_loading=flow.max(axis=1),limit_pass=good,
            line_ids=['|'.join(sorted(row)) for row in events]),index=n.snapshots)
def check(ref,out):
    if not out.index.equals(ref.index) or not ref.index.is_unique or not len(ref):
        raise ValueError('快照时间标签错位')
    k=['min_vm','max_loading']
    err=np.abs(ref[k].to_numpy()-out[k].to_numpy()).max(axis=0)
    diff=int((ref.line_ids!=out.line_ids).sum())
    limits=int((ref.limit_pass!=out.limit_pass).sum())
    if not (np.isfinite(err).all() and max(err)<1e-7 and diff==limits==0):
        raise ValueError(f'复核差异 {err}, 线路 {diff}, 判断 {limits}')
    return dict(vm_abs=float(err[0]),loading_abs=float(err[1]),line_diff=diff,limit_diff=limits,
                overload_hours=int((ref.line_ids!='').sum()),events=sum(len(x.split('|')) for x in ref.line_ids if x))

def trial(nb,hours,rep):
    new=network if nb==2 else grid
    t=time.perf_counter_ns
    n=new(hours,True)
    tic=t()
    ok=n.optimize(solver_name='highs',solver_options={'threads':1},log_to_console=False)
    if ok[0]!='ok' or ok[1]!='optimal':raise ArithmeticError(str(ok))
    sec=(t()-tic)/1e9
    ref=new(hours,True)
    ref.generators_t.p_set=n.generators_t.p.copy()
    ref.storage_units_t.p_set=n.storage_units_t.p.copy()
    plan=pd.concat({'load':n.loads_t.p_set,'gen':n.generators_t.p,'storage':n.storage_units_t.p,'soc':n.storage_units_t.state_of_charge},axis=1)
    tag=f'{nb}-{hours}'
    path=folder/('plan-'+tag+'.csv.gz')
    plan.to_csv(path,compression={'method':'gzip','mtime':0})
    digest=hashlib.sha256(plan.to_csv().encode()).hexdigest()
    tic=t()
    w=Replay(command=json.loads(os.environ['VOLT_COMMAND']) if 'VOLT_COMMAND' in os.environ else None)
    w.start();cold=t()-tic
    emit(task='plan',buses=nb,hours=hours,plan=digest,optimize_s=sec,connect_ns=cold)
    try:
        for i in range(-1,rep):
            order=['pp','volt'] if i%2==0 else ['volt','pp']
            dt={};rows={}
            for a in order:
                tic=t()
                r=reference(ref) if a=='pp' else w.run(n)
                dt[a]=t()-tic;rows[a]=r
            errors=check(rows['pp'],rows['volt'])
            if i==0:
                tic=t()
                both=rows['pp'].join(rows['volt'],rsuffix='_volt')
                both.to_csv(folder/('rows-'+tag+'.csv.gz'),compression={'method':'gzip','mtime':0})
                emit(task='export',buses=nb,hours=hours,paired_export_ns=t()-tic)
            emit(task='first' if i<0 else 'pair',plan=digest,index=i,first='pypsa' if order[0]=='pp' else 'volt',
                 buses=nb,hours=hours,pypsa_ns=dt['pp'],volt_ns=dt['volt'],**errors,**w.stats[-1])
        full=w.run(n,True)
        vm=np.array([[v[1] for v in r['voltage']] for r in full])
        deg=np.array([[v[2] for v in r['voltage']] for r in full])
        assert all([v[0] for v in r['voltage']]==list(range(1,nb+1)) for r in full)
        dv=float(abs(vm-ref.buses_t.v_mag_pu.values).max())
        da=float(abs((deg-np.rad2deg(ref.buses_t.v_ang.values)+180)%360-180).max())
        emit(task='audit',buses=nb,hours=hours,bus_hours=int(vm.size),vm=dv,deg=da)
        assert max(dv,da)<1e-7
    finally:w.close()
if __name__=='__main__':
    emit(task='env',python=platform.python_version(),versions={k:version(k) for k in ['pypsa','highspy','numpy','pandas','scipy','linopy']})
    fail=0
    for b,h in ([(2,24),(100,24)] if os.getenv('SMOKE') else [(2,24),(2,168),(100,24),(100,168),(2,8760)]):
        try:trial(b,h,1 if os.getenv('SMOKE') else 5)
        except Exception as e:
            traceback.print_exc()
            emit(task='failed',buses=b,hours=h,detail=str(e)[:250]);fail+=1
    emit(task='complete',failures=fail)
    sys.exit(bool(fail))
