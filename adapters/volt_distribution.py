"""Explicit PP 3.5 compatibility path for missing bus limits / independently fed islands.
Use PP for conversion and terminal admittances; each island is solved by VOLT.
"""
import copy,json
import numpy as np
import pandas as pd
from volt_common import active,_pipe,BINARY

def prepare_distribution(net, *, binary=BINARY, voltage_limits=None):
    """Freeze one balanced network. Call the returned function with a load multiplier.
    Each call solves a new state, scaling only constant-power loads, keeping sgen
    fixed. Results belong to this snapshot. Re-prepare for any other ledger edit.
    """
    limits=voltage_limits
    from pandapower.converter.pypower.to_ppc import to_ppc
    from pandapower.pypower.makeYbus import makeYbus
    from pandapower.pypower.idx_brch import BR_G,BR_G_ASYM,BR_B_ASYM,BR_R_ASYM,BR_X_ASYM
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    for tab in ("asymmetric_load","asymmetric_sgen","dcline","impedance","ward","xward","motor","storage","svc","tcsc","ssc","vsc","line_dc","source_dc","controller"):
        if tab in net and len(active(net[tab])):raise ValueError("unsupported "+tab)
    for tab in ("bus","line","trafo","trafo3w","switch"):
        if not net[tab].index.is_unique:raise ValueError("duplicate "+tab)
    if len(net.switch) and (net.switch.z_ohm.fillna(0)!=0).any():raise ValueError("nonideal switch")
    for key in ("const_z_p_percent","const_z_q_percent","const_i_p_percent","const_i_q_percent"):
        if key in net.load and (net.load[key].fillna(0)!=0).any():raise ValueError("constant power loads required")
    if limits is not None:
        lo,hi=map(float,limits)
        if not 0<lo<=hi<np.inf:raise ValueError("voltage_limits")
    g=copy.deepcopy(net)
    p=to_ppc(g,init='flat',trafo_model='pi',mode='pf',voltage_depend_loads=False,
             check_connectivity=True,calculate_voltage_angles=True)
    base=float(p['baseMVA'])
    refs=g._pd2ppc_lookups
    mask=np.asarray(p['internal']['branch_is'],dtype=bool)
    # to_ppc exports optional extended columns separately. Preserve the
    # external branch mask when the converter omits disconnected branches.
    raw=np.zeros((len(p['branch']),max(26,BR_B_ASYM+1)))
    raw[:,:13]=p['branch'][:,:13].real
    for name,k in (("branch_g",BR_G),("branch_g_asym",BR_G_ASYM),("branch_b_asym",BR_B_ASYM),
                   ("branch_r_asym",BR_R_ASYM),("branch_x_asym",BR_X_ASYM)):
        if name in p:
            values=np.asarray(p[name]).real
            raw[:,k]=values[mask] if len(values)==len(mask) else values
    b=p['bus'][:,:13].real.copy()
    a=raw[:,:13].copy()
    gen=p['gen'][:,:10].real.copy()
    if int(mask.sum())!=len(a) or not np.array_equal(b[:,0],np.arange(len(b))):
        raise ValueError("PP branch mapping")
    if np.any(raw[:,[BR_G_ASYM,BR_B_ASYM,BR_R_ASYM,BR_X_ASYM]]):raise ValueError("asymmetric model")
    y,yf,yt=makeYbus(base,p['bus'],raw)
    f,z=a[:,0].astype(int),a[:,1].astype(int)
    tap=np.where(a[:,8]==0,1,a[:,8])
    np.add.at(b[:,4],f,raw[:,BR_G]*base*.5/tap**2)
    np.add.at(b[:,4],z,raw[:,BR_G]*base*.5)
    # Thermal decisions below use actual terminal currents and nameplates.
    a[:,5:8]=0
    b[:,11:13]=[2,0]
    islands,labels=connected_components(coo_matrix((np.ones(len(f)),(f,z)),shape=(len(b),len(b))),directed=False)
    # A 150-degree distribution transformer can put flat start outside
    # the Newton basin. Propagate no-load phase shifts along a spanning tree.
    adj=[[] for _ in b]
    for i,j,shift in zip(f,z,raw[:,9]):
        adj[i].append((j,-shift));adj[j].append((i,shift))
    pending=list(np.flatnonzero(b[:,1]==3));seen=set(pending)
    while pending:
        i=pending.pop()
        for j,shift in adj[i]:
            if j not in seen:
                b[j,8]=b[i,8]+shift
                pending.append(j);seen.add(j)
    # Resolve all external IDs before solving. Freeze data, including load
    # powers, so a future caller cannot change this snapshot via the source net.
    consumption=np.zeros((len(b),2))
    load=active(g.load)
    if len(load):
        buses=refs['bus'][load.bus.to_numpy(dtype=int)]
        valid=(buses>=0)&(buses<len(b))
        power=load[['p_mw','q_mvar']].to_numpy(float)*load.scaling.to_numpy(float)[:,None]
        if not np.isfinite(power).all():raise ValueError('load power')
        np.add.at(consumption,buses[valid],power[valid])
    circuits=[]
    for island in range(islands):
        indices=np.flatnonzero(labels==island)
        br=a[labels[f]==island].copy()
        units=gen[labels[gen[:,0].astype(int)]==island].copy()
        if (b[indices,1]==3).sum()!=1:raise ValueError("one slack per supplied island required")
        br[:,:2]+=1;units[:,0]+=1
        frozen=json.dumps(dict(baseMVA=base,branch=br.tolist(),gen=units.tolist()),
                          allow_nan=False,separators=(',',':'))[:-1].encode()
        circuits.append((indices,frozen+b',"bus":'))
    nodes=[];missing=[];out=[]
    for name,row in active(g.bus).iterrows():
        k=refs['bus'][name]
        if k<0 or k>=len(b):
            out.append(name);continue
        low,high=(row.get(c,np.nan) for c in ('min_vm_pu','max_vm_pu')) if limits is None else (lo,hi)
        known=pd.notna(low) and pd.notna(high)
        if known and not 0<low<=high<np.inf:raise ValueError(f'bus[{name}] invalid limits')
        if not known:missing.append(name)
        nodes.append((name,int(k),float(row.vn_kv),low,high,known))
    by_row={j:i for i,j in enumerate(np.flatnonzero(mask))}
    mappings=[];excluded=[]
    for kind,tab in enumerate(('line','trafo','trafo3w'),1):
        if tab not in refs['branch']:continue
        begin,end=refs['branch'][tab]
        rows=list(g[tab].itertuples())
        for j in range(begin,end):
            w,loc=divmod(j-begin,len(rows))
            row=rows[loc];key=row.Index
            if j not in by_row:
                excluded.append((tab,key));continue
            if tab=='line':nom=row.max_i_ka*row.df*row.parallel
            elif tab=='trafo':nom=row.sn_mva*row.df*row.parallel
            else:nom=getattr(row,'sn_'+('hv','mv','lv')[w]+'_mva')
            if not np.isfinite(nom) or nom<=0:raise ValueError(f'{tab}[{key}] missing rating')
            lim=getattr(row,'max_loading_percent',100.)
            if pd.isna(lim):lim=100.
            if not np.isfinite(lim) or lim<=0:raise ValueError('loading limit')
            mappings.append((kind,tab,key,w,by_row[j],float(nom),float(lim)))
    def run(load_scale=1.):
        scale=float(load_scale)
        if not np.isfinite(scale) or scale<0:raise ValueError('load_scale')
        u=b.copy()
        u[:,2:4]+=(scale-1.)*consumption
        volts=np.full(len(b),complex(np.nan,0))
        errs=[]
        for island,(indices,prefix) in enumerate(circuits):
            buses=u[indices].copy()
            buses[:,0]+=1
            data=prefix+json.dumps(buses.tolist(),allow_nan=False,separators=(',',':')).encode()+b'}'
            r=_pipe([str(binary),'solve','-','--tol','1e-10','--max-it','40','--init','case'],data)
            if not r['converged']:raise ArithmeticError((island,r['status'],r.get('bus')))
            v=np.asarray(r['voltage'],float)
            if v.shape!=(len(indices),3) or not np.array_equal(v[:,0],indices+1):raise ValueError('island order')
            volts[indices]=v[:,1]*np.exp(1j*np.deg2rad(v[:,2]))
            errs.append(r['max_mismatch_pu'])
        inj=volts*np.conj(y@volts)+(u[:,2]+1j*u[:,3])/base
        np.add.at(inj,gen[:,0].astype(int),-(gen[:,1]+1j*gen[:,2])/base)
        err=max(abs(inj.real[b[:,1]!=3]).max(initial=0),abs(inj.imag[b[:,1]==1]).max(initial=0))
        if not np.isfinite(volts).all() or not err<1e-7:raise ArithmeticError(("PP_Y_RESIDUAL",float(err)))
        vm=abs(volts);angle=np.angle(volts,deg=True)
        buses=[];bad=[]
        for name,k,kv,low,high,known in nodes:
            good=bool(low<=vm[k]<=high) if known else None
            if good is False:bad.append(('bus',name))
            buses.append(dict(original_bus=name,compiled_bus=k+1,vm_pu=float(vm[k]),va_deg=float(angle[k]),
                              kv=float(vm[k]*kv),within_limit=good))
        sf=base*volts[f]*np.conj(yf@volts)
        st=base*volts[z]*np.conj(yt@volts)
        af=abs(sf)/(np.sqrt(3)*vm[f]*b[f,9]);at=abs(st)/(np.sqrt(3)*vm[z]*b[z,9])
        devices=[]
        for kind,tab,key,w,i,nom,lim in mappings:
            if kind==1:value=max(af[i],at[i])
            elif kind==2:value=max(abs(sf[i]),abs(st[i]))
            else:value=abs(sf[i] if w==0 else st[i])
            pct=float(100*value/nom)
            if not np.isfinite(pct):raise ArithmeticError('terminal current')
            if pct>lim:bad.append((tab,key))
            devices.append(dict(kind=kind,branch=int(i+1),element=tab,original_id=key,winding=w+1 if kind==3 else 0,
                                from_ka=float(af[i]),to_ka=float(at[i]),from_mva=float(abs(sf[i])),to_mva=float(abs(st[i])),
                                loss_mw=float((sf[i]+st[i]).real),loading_percent=pct,within_limit=bool(pct<=lim)))
        state='UNSUPPLIED' if out else 'LIMITS_INCOMPLETE' if missing else 'LIMIT_VIOLATION' if bad else 'LIMITS_CHECKED'
        return dict(mode='PP_CONVERSION_VOLT_PF',status=state,islands=int(islands),converged=True,
                    limits_pass=None if missing or out else not bad,limit_source='operator' if limits is not None else 'ledger',
                    check_scope='bus_voltage_and_equipment',buses=buses,equipment=devices,out_of_service=excluded.copy(),
                    max_mismatch_pu=max(errs+[float(err)]),unsupplied=out.copy(),missing_bus_limits=missing.copy(),violations=bad)
    return run

def distribution(net,binary,limits):
    from volt_feeders import direct
    r=direct(net,binary,limits)
    if r is None:
        r=prepare_distribution(net,binary=binary,voltage_limits=limits)()
    net['res_volt_bus']=pd.DataFrame(r['buses']).set_index('original_bus')
    net['res_volt_equipment']=pd.DataFrame(r['equipment'])
    net['res_volt_gen']=pd.DataFrame()
    net['volt_status']=r['status']
    net['volt_diagnostic']={k:r[k] for k in ('unsupplied','missing_bus_limits','violations')}
    return r
