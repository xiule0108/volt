"""Single-call, balanced constant-PQ feeders for pandapower 3.5.

Return None for models that require pandapower's general converter. All
arrays are built from this invocation. No retained network or solved state.
"""
import json
import numpy as np
import pandas as pd
from volt_common import _pipe

_OTHER = ('asymmetric_load asymmetric_sgen dcline impedance ward xward motor '
          'storage svc tcsc ssc vsc line_dc source_dc controller gen shunt '
          'trafo3w bus_dc load_dc').split()


def _limits(tab):
    if 'max_loading_percent' not in tab:
        return np.full(len(tab),100.)
    v=tab.max_loading_percent.to_numpy(float)
    return np.where(np.isnan(v),100.,v)


def _map(ids, values):
    try:
        return np.array([ids[v] for v in values.tolist()],dtype=int)
    except KeyError as exc:
        raise ValueError('unknown equipment or bus index '+str(exc)) from exc


def _islands(n, f, t, shifts, refs, theta):
    adj=[[] for _ in range(n)]
    for i,j,d in zip(f.tolist(),t.tolist(),shifts.tolist()):
        adj[i].append((j,-d))
        adj[j].append((i,d))
    group=[-1]*n
    for k,node in enumerate(refs):
        if group[node]!=-1:
            return None
        group[node]=k
        stack=[node]
        while stack:
            i=stack.pop()
            for j,d in adj[i]:
                if group[j]<0:
                    theta[j]=theta[i]+d
                    group[j]=k
                    stack.append(j)
    if -1 in group:
        return None
    return np.asarray(group)


def direct(net,binary,limits):
    if any(len(net.get(tab,())) for tab in _OTHER):
        return None
    bus,line,tr,ext,sw,load,sgen=(net[k] for k in ('bus','line','trafo','ext_grid','switch','load','sgen'))
    if not (len(bus) and len(line) and len(tr) and len(ext)):
        return None
    for tab in (bus,line,tr,ext,load,sgen):
        if not tab.index.is_unique or tab.index.dtype.kind not in 'iu':
            return None
        if len(tab) and (tab.in_service.dtype.kind!='b' or not tab.in_service.to_numpy().all()):
            return None
    for k in ('const_z_p_percent','const_i_p_percent','const_z_q_percent','const_i_q_percent'):
        if k in load and load[k].to_numpy(float).any():
            return None
    if line.g_us_per_km.to_numpy(float).any() or ('tap_dependency_table' in tr and tr.tap_dependency_table.to_numpy().any()):
        return None
    if 'tap2_pos' in tr and tr.tap2_pos.notna().any():
        return None
    if 'tap_changer_type' not in tr:
        return None
    step=tr.tap_step_percent.to_numpy(float)
    pos=tr.tap_pos.to_numpy(float)
    neutral=tr.tap_neutral.to_numpy(float)
    ratio=np.ones(len(tr))
    for j,(side,kind,angle) in enumerate(zip(tr.tap_side,tr.tap_changer_type,tr.tap_step_degree)):
        if pd.isna(side) and np.isnan(pos[j]) and np.isnan(step[j]):
            continue
        if (pd.isna(side) or pd.isna(kind) or side!='hv' or kind!='Ratio'
                or (pd.notna(angle) and angle!=0)):
            return None
        ratio[j]+=(pos[j]-neutral[j])*step[j]*.01
    base=float(net.sn_mva)
    hz=float(net.f_hz)
    if not (0<base<np.inf and 0<hz<np.inf and np.all((ratio>0)&np.isfinite(ratio))):
        raise ValueError('feeder base or ratio')
    ids=bus.index.tolist()
    index=dict(zip(ids,range(len(ids))))
    kv=bus.vn_kv.to_numpy(float)
    lf=_map(index,line.from_bus)
    lt=_map(index,line.to_bus)
    hv=_map(index,tr.hv_bus)
    lv=_map(index,tr.lv_bus)
    if (not np.array_equal(kv[lf],kv[lt]) or not np.array_equal(kv[hv],tr.vn_hv_kv)
            or not np.array_equal(kv[lv],tr.vn_lv_kv)):
        return None
    f=np.concatenate((lf,hv))
    t=np.concatenate((lt,lv))
    if (f==t).any():
        return None
    # Each ideal open line end retains charging at its floating terminal.
    extra=[]
    if len(sw):
        if (not sw.index.is_unique or sw.closed.dtype.kind!='b' or sw.z_ohm.to_numpy(float).any()
                or not set(sw.et).issubset({'l','t'})):
            return None
        lines=dict(zip(line.index,range(len(line))))
        trafos=dict(zip(tr.index,range(len(line),len(f))))
        for kind,bus_id,device,closed in zip(sw.et,sw.bus,sw.element,sw.closed):
            k=(lines if kind=='l' else trafos).get(device)
            i=index.get(bus_id)
            if k is None or i not in (f[k],t[k]):
                return None
            if not closed:
                if kind!='l':
                    return None
                end=f if i==f[k] else t
                end[k]=len(ids)+len(extra)
                extra.append(kv[i])
    volts_kv=np.concatenate((kv,np.asarray(extra)))
    length=line.length_km.to_numpy(float)
    parallel=line.parallel.to_numpy(float)
    power=tr.sn_mva.to_numpy(float)
    units=tr.parallel.to_numpy(float)
    limits_mva=np.concatenate((line.max_i_ka.to_numpy(float)*line.df.to_numpy(float)*parallel,
                               power*tr.df.to_numpy(float)*units))
    threshold=np.concatenate((_limits(line),_limits(tr)))
    for arr in (volts_kv,length,parallel,power,units,limits_mva,threshold):
        if not np.all((arr>0)&np.isfinite(arr)):
            raise ValueError('invalid feeder rating')
    zbase=kv[lf]**2/base
    z_line=(line.r_ohm_per_km.to_numpy(float)+1j*line.x_ohm_per_km.to_numpy(float))*length/(parallel*zbase)
    b_line=2*np.pi*hz*1e-9*line.c_nf_per_km.to_numpy(float)*length*parallel*zbase
    r=tr.vkr_percent.to_numpy(float)
    z=tr.vk_percent.to_numpy(float)
    iron=tr.pfe_kw.to_numpy(float)*.001
    no_load=tr.i0_percent.to_numpy(float)*.01*power
    if np.any((r<0)|(z<=r)|(iron<0)|(no_load<0)):
        return None
    z_tr=(r+1j*np.sqrt(z*z-r*r))*.01*base/(power*units)
    # Match pandapower's pi model if the stated no-load VA is below the iron loss.
    y_tr=(iron-1j*np.sqrt(np.maximum(0.,no_load**2-iron**2)))*units/base
    series=np.concatenate((z_line,z_tr))
    shunt=np.concatenate((1j*b_line,y_tr))
    tap=np.concatenate((np.ones(len(line)),ratio))
    shift=np.concatenate((np.zeros(len(line)),tr.shift_degree.to_numpy(float)))
    b=np.zeros((len(volts_kv),13))
    b[:,0]=np.arange(1,len(b)+1)
    b[:,1]=b[:,6]=b[:,7]=b[:,10]=1.
    b[:,9]=volts_kv
    b[:,11]=2.
    refs=_map(index,ext.bus)
    b[refs,1]=3
    b[refs,7]=ext.vm_pu.to_numpy(float)
    b[refs,8]=ext.va_degree.to_numpy(float)
    group=_islands(len(b),f,t,shift,refs,b[:,8])
    if group is None:
        return None
    for tab,sign in ((load,1.),(sgen,-1.)):
        if len(tab):
            loc=_map(index,tab.bus)
            scale=sign*tab.scaling.to_numpy(float)
            np.add.at(b[:,2],loc,scale*tab.p_mw.to_numpy(float))
            np.add.at(b[:,3],loc,scale*tab.q_mvar.to_numpy(float))
    np.add.at(b[:,4],f,.5*base*shunt.real/tap**2)
    np.add.at(b[:,4],t,.5*base*shunt.real)
    br=np.zeros((len(f),13))
    br[:,0]=f+1
    br[:,1]=t+1
    br[:,2]=series.real
    br[:,3]=series.imag
    br[:,4]=shunt.imag
    br[:,8]=tap
    br[:,9]=shift
    br[:,10]=1
    br[:,11:]=[-360,360]
    v=np.empty(len(b),complex)
    peak=0.
    for k,i in enumerate(refs):
        rows=np.flatnonzero(group==k)
        if len(rows)<2:
            return None
        gen=[[int(i+1),0,0,0,0,b[i,7],base,1,0,0]]
        arg=dict(baseMVA=base,bus=b[rows].tolist(),branch=br[group[f]==k].tolist(),gen=gen)
        data=json.dumps(arg,separators=(',',':'),allow_nan=False).encode()
        ans=_pipe([str(binary),'solve','-','--tol','1e-10','--max-it','40','--init','case'],data)
        if not ans['converged']:
            raise ArithmeticError((k,ans['status'],ans.get('bus')))
        out=np.asarray(ans['voltage'],float)
        if out.shape!=(len(rows),3) or not np.array_equal(out[:,0],rows+1):
            raise ValueError('feeder bus order')
        v[rows]=out[:,1]*np.exp(1j*np.deg2rad(out[:,2]))
        peak=max(peak,ans['max_mismatch_pu'])
    # Reconstruct currents from equipment data, including both magnetizing halves.
    turns=tap*np.exp(1j*np.deg2rad(shift))
    w=v[f]/turns
    current=(w-v[t])/series
    sf=base*v[f]*np.conj((current+.5*w*shunt)/turns.conj())
    st=base*v[t]*np.conj(-current+.5*v[t]*shunt)
    mismatch=(b[:,2]+1j*b[:,3])/base
    np.add.at(mismatch,f,sf/base)
    np.add.at(mismatch,t,st/base)
    err=float(np.max(np.abs(mismatch[b[:,1]==1]),initial=0.))
    if not np.isfinite(v).all() or not err<1e-7:
        raise ArithmeticError(('FEEDER_RESIDUAL',err))
    vm=np.abs(v)
    angle=np.angle(v,deg=True)
    af=np.abs(sf)/(np.sqrt(3.)*vm[f]*volts_kv[f])
    at=np.abs(st)/(np.sqrt(3.)*vm[t]*volts_kv[t])
    value=np.maximum(abs(sf),abs(st))
    value[:len(line)]=np.maximum(af[:len(line)],at[:len(line)])
    pct=100*value/limits_mva
    if not np.isfinite(pct).all():
        raise ArithmeticError('feeder terminal current')
    bad=[]
    missing=[]
    nodes=[]
    if limits is None:
        low,high=[bus[c].to_numpy(float) if c in bus else np.full(len(ids),np.nan)
                  for c in ('min_vm_pu','max_vm_pu')]
    else:
        lo,hi=map(float,limits)
        if not 0<lo<=hi<np.inf:
            raise ValueError('voltage_limits')
        low,high=np.full(len(ids),lo),np.full(len(ids),hi)
    for k,name in enumerate(ids):
        ok=None
        if np.isnan(low[k]) or np.isnan(high[k]):
            missing.append(name)
        else:
            if not 0<low[k]<=high[k]<np.inf:
                raise ValueError(f'bus[{name}] invalid limits')
            ok=bool(low[k]<=vm[k]<=high[k])
            if not ok:
                bad.append(('bus',name))
        nodes.append(dict(original_bus=name,compiled_bus=k+1,vm_pu=float(vm[k]),va_deg=float(angle[k]),
                          kv=float(vm[k]*kv[k]),within_limit=ok))
    devices=[]
    for k,name in enumerate(line.index.tolist()+tr.index.tolist()):
        kind,tab=(1,'line') if k<len(line) else (2,'trafo')
        ok=bool(pct[k]<=threshold[k])
        if not ok:
            bad.append((tab,name))
        devices.append(dict(kind=kind,element=tab,branch=k+1,original_id=name,winding=0,
                       from_ka=float(af[k]),to_ka=float(at[k]),from_mva=float(abs(sf[k])),
                       to_mva=float(abs(st[k])),loss_mw=float((sf[k]+st[k]).real),
                       loading_percent=float(pct[k]),within_limit=ok))
    status='LIMITS_INCOMPLETE' if missing else ('LIMIT_VIOLATION' if bad else 'LIMITS_CHECKED')
    return dict(mode='DIRECT_FEEDER_VOLT_PF',status=status,islands=len(refs),converged=True,
                limits_pass=None if missing else not bad,limit_source='operator' if limits is not None else 'ledger',
                check_scope='bus_voltage_and_equipment',buses=nodes,equipment=devices,out_of_service=[],
                max_mismatch_pu=max(peak,err),unsupplied=[],missing_bus_limits=missing,violations=bad)
