"""Independent sparse linear dispatch for fixed, continuous PyPSA networks.
MW throughout, snapshot durations in hours. No calls into n.optimize or Linopy.
"""
import time
import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
import highspy as hs
from volt_common import BINARY, _pipe

def _run_storage(d,command,initial,answer=None):
    h,s=d['nt'],d['ns']
    width=6 if answer is None else 9
    record=np.empty((s,3+h*width),dtype="<f8")
    record[:,0]=d['cyc'];record[:,1]=initial;record[:,2]=d['cap']
    rows=record[:,3:].reshape(s,h,width).transpose(1,0,2)
    for j,key in enumerate(('dt','es','ed','ret','charge','discharge')):rows[:,:,j]=d[key]
    if answer is not None:
        for j,v in enumerate(answer,6):rows[:,:,j]=v
    op='storage-model' if answer is None else 'storage-check'
    payload=np.array([33001,s,h],dtype='<f8').tobytes()+record.tobytes()
    result=command(op,payload) if callable(command) else _pipe([*command,op,'-'],payload)
    if isinstance(result,dict) and "error" in result:
        a=result.get('asset');k=result.get('step')
        raise ArithmeticError((result['error'],d['assets'][a],str(d['snapshots'][k])))
    if answer is None:return np.asarray(result,dtype=float).reshape(s,h,4).transpose(1,0,2)
    if result["assets"]!=s or result["steps"]!=h:raise ValueError('short storage certificate')
    return result['max_mwh']


def _coeffs(n,ss):
    g=n.generators; s=n.storage_units; l=n.lines; b=n.buses
    if any(len(getattr(n,k,())) for k in ('links','stores','transformers','shunt_impedances','processes','global_constraints')):
        raise ValueError('unsupported coupling or asset')
    if getattr(n,'has_scenarios',False) or isinstance(ss,pd.MultiIndex) or not ss.is_unique or not len(ss):
        raise ValueError('one deterministic period')
    if not len(g) or not len(s) or not len(b):raise ValueError('generator, storage and bus required')
    for t in (g,s,l,b,n.loads):
        if not t.index.is_unique or ('active' in t and not t.active.all()):raise ValueError('inactive or duplicate asset')
    for t,cols in [(g,('p_nom_extendable','committable')),(s,('p_nom_extendable','committable')),(l,('s_nom_extendable',))]:
        if any(c in t and t[c].any() for c in cols):raise ValueError('fixed continuous assets required')
    if not ((b.carrier=='AC').all() and (b.v_nom>0).all() and (l.type=='').all() and (l.x>0).all()):
        raise ValueError('explicit positive line reactance on AC buses required')
    if (g.sign!=1).any() or (s.sign!=1).any() or (n.loads.sign!=-1).any():raise ValueError('asset sign')
    if ((g.e_sum_min!=-np.inf)|(g.e_sum_max!=np.inf)).any():raise ValueError('generation energy budget')
    def dense(kind,attr,allow_nan=False):
        a=n.get_switchable_as_dense(kind,attr,snapshots=ss).to_numpy(dtype=float,na_value=np.nan)
        if np.isinf(a).any() or (not allow_nan and np.isnan(a).any()):raise ValueError(kind+'.'+attr)
        return a
    for kind,tab in [('Generator',g),('StorageUnit',s)]:
        for attr in ('ramp_limit_up','ramp_limit_down','p_set','p_dispatch_set','p_store_set'):
            if attr in tab and np.isfinite(dense(kind,attr,True)).any():raise ValueError(kind+'.'+attr)
        for attr in ('marginal_cost_quadratic','inflow','marginal_cost_storage','spill_cost','stand_by_cost'):
            if attr in tab and np.any(dense(kind,attr)!=0):raise ValueError(kind+'.'+attr)
    def at(x):
        i=b.index.get_indexer(x)
        if (i<0).any():raise ValueError('unknown bus')
        return i
    f=at(l.bus0);t=at(l.bus1)
    kv=b.v_nom.to_numpy()[f]
    if (kv!=b.v_nom.to_numpy()[t]).any() or np.any(f==t):raise ValueError('line endpoints')
    x=l.x.to_numpy()/kv**2
    if not np.isfinite(x).all() or not (x>0).all():raise ValueError('reactance')
    p=g.p_nom.to_numpy(); q=s.p_nom.to_numpy()
    weights=n.snapshot_weightings.loc[ss]
    o=weights.objective.to_numpy()[:,None];dt=weights.stores.to_numpy()[:,None]
    life=1.-dense('StorageUnit','standing_loss')
    es=dense('StorageUnit','efficiency_store');ed=dense('StorageUnit','efficiency_dispatch')
    if any((a<=0).any() or not np.isfinite(a).all() for a in (o,dt,es,ed,life)) or any((a>1).any() for a in (es,ed,life)):raise ValueError('duration or efficiency')
    lo=dense('Generator','p_min_pu')*p;hi=dense('Generator','p_max_pu')*p
    cost=dense('Generator','marginal_cost')
    charge=-q*dense('StorageUnit','p_min_pu');discharge=q*dense('StorageUnit','p_max_pu')
    scost=dense('StorageUnit','marginal_cost')
    fix=dense('StorageUnit','state_of_charge_set',True)
    cap=q*s.max_hours.to_numpy()
    if (fix<0).any() or (fix>cap).any():raise ValueError('SOC target')
    rate=l.s_nom.to_numpy()*dense('Line','s_max_pu')
    if (rate<=0).any() or (p<0).any() or (q<0).any():raise ValueError('rating')
    load=np.zeros((len(ss),len(b)))
    np.add.at(load.T,at(n.loads.bus),dense('Load','p_set').T)
    return dict(ng=len(g),ns=len(s),nb=len(b),nl=len(l),nt=len(ss),load=load,f=f,t=t,x=x,gb=at(g.bus),sb=at(s.bus),
        rate=rate,lo=lo,hi=hi,charge=charge,discharge=discharge,cap=cap,fix=fix,cost=cost,scost=scost,
        cyc=s.cyclic_state_of_charge.to_numpy(bool),init=s.state_of_charge_initial.to_numpy(float),
        dt=dt,o=o,es=es,ed=ed,ret=life**dt)

def _model(d,initial,command):
    h,b,l,g,s=(d[k] for k in ('nt','nb','nl','ng','ns'))
    f,t=d['f'],d['t']
    # A spanning tree determines angles exactly up to the reference. Mesh
    # cases add one angle per bus and enforce every branch equation.
    from scipy.sparse.csgraph import connected_components
    net=coo_matrix((np.ones(l),(f,t)),shape=(b,b))
    if connected_components(net,directed=False,return_labels=False)!=1:raise ValueError('ISLAND')
    mesh=l>=b
    size=g+3*s+l+int(mesh)*b
    idx=np.arange(h*size,dtype=np.int32).reshape(h,size)
    pg,c,u,e,flow,theta=np.split(idx,np.cumsum([g,s,s,s,l]),axis=1)
    width=b+s+int(mesh)*l
    base=np.arange(h,dtype=np.int32)[:,None]*width
    eq=np.zeros((h,width))
    eq[:,:b]=d['load']
    co=[];ro=[];va=[]
    def add(rows,cols,values):
        r,j,v=np.broadcast_arrays(rows,cols,values)
        ro.append(r.ravel());co.append(j.ravel());va.append(v.ravel())
    add(base+d['gb'],pg,1.)
    add(base+d['sb'],c,-1.);add(base+d['sb'],u,1.)
    add(base+f,flow,-1.);add(base+t,flow,1.)
    if mesh:
        line=base+b+s+np.arange(l)
        add(line,theta[:,f],1.);add(line,theta[:,t],-1.);add(line,flow,-d['x'])
    state=base+b+np.arange(s)
    add(state,e,1.)

    # In single-horizon PyPSA the initial amount enters hour 0 directly.
    # A rolling window must decay the previous terminal state at the seam.
    if initial is None:initial=d['init']
    else:initial=np.asarray(initial)*d['ret'][0]
    if initial.shape!=(s,) or not np.isfinite(initial).all() or (initial<0).any() or (initial>d['cap']+1e-7).any():raise ValueError('initial SOC')
    d['start_mwh']=initial
    coeffs=_run_storage(d,command,initial)
    add(state,c,-coeffs[:,:,0]);add(state,u,coeffs[:,:,1])
    add(state,np.roll(e,1,axis=0),-coeffs[:,:,2])
    eq[:,b:b+s]=coeffs[:,:,3]
    mat=coo_matrix((np.concatenate(va),(np.concatenate(ro),np.concatenate(co))),shape=(h*width,h*size)).tocsr()
    mat.eliminate_zeros()
    cost=np.zeros(idx.size);lb=np.zeros(idx.size);ub=np.zeros(idx.size)
    cost[pg]=d['cost']*d['o'];cost[u]=d['scost']*d['o']
    lb[pg]=d['lo'];ub[pg]=d['hi']
    ub[c]=d['charge'];ub[u]=d['discharge']
    ub[e]=np.where(np.isnan(d['fix']),d['cap'],d['fix']);lb[e]=np.nan_to_num(d['fix'])
    ub[flow]=d['rate'];lb[flow]=-d['rate']
    if mesh:ub[theta[:,1:]]=np.inf;lb[theta[:,1:]]=-np.inf
    if any(not np.isfinite(a).all() for a in (eq,mat.data,cost,ub[idx[:,:g+3*s+l]],lb[idx[:,:g+3*s+l]])) or (lb>ub).any():raise ValueError('invalid LP bounds')
    problem=hs.HighsLp()
    problem.num_col_=idx.size;problem.num_row_=eq.size
    problem.col_cost_=cost;problem.col_lower_=lb;problem.col_upper_=ub
    problem.row_lower_=problem.row_upper_=eq.ravel()
    m=problem.a_matrix_
    m.format_=hs.MatrixFormat.kRowwise;m.start_=mat.indptr;m.index_=mat.indices;m.value_=mat.data
    return problem,(pg,c,u,e,flow,theta),mat,eq,cost,lb,ub

def optimize_storage(n,snapshots=None,*,initial=None,command=None):
    """Return new labelled tables. Initial is the carried, pre-decay MWh vector."""
    start=time.perf_counter()
    ss=n.snapshots if snapshots is None else pd.Index(snapshots)
    d=_coeffs(n,ss)
    if initial is not None and d['cyc'].any():raise ValueError('cyclic requires one horizon')
    command=command or [str(BINARY)]
    d.update(assets=n.storage_units.index,snapshots=ss)
    lp,cols,a,rhs,cost,lb,ub=_model(d,initial,command)
    h=hs.Highs()
    for key,val in [('output_flag',False),('threads',1),('primal_feasibility_tolerance',1e-8),('dual_feasibility_tolerance',1e-8)]:
        if h.setOptionValue(key,val)!=hs.HighsStatus.kOk:raise ValueError(key)
    if h.passModel(lp)!=hs.HighsStatus.kOk:raise ValueError('HiGHS rejected model')
    t=time.perf_counter()
    if h.run()!=hs.HighsStatus.kOk or h.getModelStatus()!=hs.HighsModelStatus.kOptimal:raise ArithmeticError(h.modelStatusToString(h.getModelStatus()))
    v=time.perf_counter()
    sol=h.getSolution();z=np.asarray(sol.col_value);y=np.asarray(sol.row_dual);dual=np.asarray(sol.col_dual)
    pg,c,u,e,f,ang=(z[col] for col in cols)
    price=y.reshape(rhs.shape)[:,:d['nb']]/d['o']
    # Independent recurrences in physical units. No reliance on solver status alone.
    inj=-d['load'].copy()
    for k,vals in [('gb',pg),('sb',u-c),('f',-f),('t',f)]:np.add.at(inj.T,d[k],vals.T)
    prev=np.roll(e,1,axis=0)*d['ret']
    prev[0]=np.where(d['cyc'],prev[0],d['init'] if initial is None else np.asarray(initial)*d['ret'][0])
    energy=e-prev-d['dt']*(c*d['es']-u/d['ed'])
    def peak(a):return float(np.max(abs(a),initial=0))
    obj=float(((pg*d['cost']).sum(axis=1)+(u*d['scost']).sum(axis=1))@d['o'].ravel())
    errors=dict(mw=peak(inj),mwh=peak(energy),bound=float(max(0.,(lb-z).max(),(z-ub).max())),
         equalities=peak(a@z-rhs.ravel()),stationarity=peak(cost-a.T@y-dual),
         complementarity=peak(np.where(dual>0,dual*(z-np.where(np.isfinite(lb),lb,z)),dual*(np.where(np.isfinite(ub),ub,z)-z))),
         objective=abs(obj-h.getObjectiveValue())/max(1,abs(obj)))
    errors["volt_mwh"]=_run_storage(d,command,d["start_mwh"],(c,u,e))
    if not all(x<1e-6 for x in errors.values()):raise ArithmeticError(errors)
    info=dict(cost=obj,errors=errors,variables=len(z),constraints=len(y),nonzeros=a.nnz,build_s=t-start,solve_s=v-t)
    for key,array,table in [('generation',pg,n.generators),('charge',c,n.storage_units),('discharge',u,n.storage_units),
                ('soc',e,n.storage_units),('price',price,n.buses),('flow',f,n.lines)]:
        info[key]=pd.DataFrame(array,index=ss,columns=table.index)
    info['extract_check_s']=time.perf_counter()-v
    return info
