"""Use Volt on a trusted, active pandapower network. Results stay in res_volt_* tables."""
from volt_common import BINARY, field, present, active, invoke, _call


def _translate(net,operation,*,breaker_ka=None,packed=False,equivalent=False):
    """Translate supported balanced equipment. Static bus and device names are reversible."""
    economic=operation in ("dcopf","opf")
    fault=operation=="fault"
    limits=breaker_ka or {}
    for key in ("asymmetric_load","asymmetric_sgen","dcline","impedance","ward","xward","motor",
                "storage","svc","tcsc","ssc","vsc","line_dc","source_dc","controller"):
        if key in net and len(active(net[key])):
            raise ValueError(f"unsupported {key} {list(active(net[key]).index)}")
    buses=active(net.bus)
    if packed and operation=="inspect" and not len(net.switch) and not len(net.trafo3w):
        return _columns(net,buses,limits,equivalent)
    ids={i:k+1 for k,i in enumerate(buses.index)}
    def node(i):
        if i not in ids:
            raise ValueError(f"offline or unknown bus {i}")
        return ids[i]
    d=dict(baseMVA=float(net.sn_mva),frequencyHz=float(net.f_hz),nodes=[],generators=[],loads=[],
           lines=[],trafo=[],trafo3w=[],switches=[],sources=[],shunts=[])
    for i,b in _rows(buses):
        d["nodes"].append([node(i),b.vn_kv,field(b,"min_vm_pu"),field(b,"max_vm_pu"),float(limits.get(i,0))])
    unit=[]
    if economic and len(net.pwl_cost):
        raise ValueError("piecewise bids")
    for key in ("ext_grid","gen"):
        for i,r in _rows(active(net[key])):
            ref=key=="ext_grid"
            if (ref and r.va_degree!=0) or (not ref and r.get("slack",False)):
                raise ValueError(f"{key} {i}: nonzero angle or additional slack")
            if economic and (present(r.get("controllable")) and not r.controllable):
                raise ValueError(f"{key} {i}: fixed control")
            if bool(r.get("reactive_capability_curve",False)):
                raise ValueError(f"{key} {i}: capability curve")
            bid=[]
            if economic:
                costs=net.poly_cost[(net.poly_cost.et==key)&(net.poly_cost.element==i)]
                if len(costs)!=1 or any(float(costs.iloc[0][col])!=0 for col in costs if col.startswith("cq")):
                    raise ValueError(f"active polynomial bid required for {key} {i}")
                c=costs.iloc[0]
                bid=[float(c.cp2_eur_per_mw2),float(c.cp1_eur_per_mw),float(c.cp0_eur)]
            if fault:
                if not ref:
                    raise ValueError(f"fault: synchronous generator {i} needs a machine model")
                d["sources"].append([node(r.bus),field(r,"s_sc_max_mva"),field(r,"rx_max")])
            unit.append((key,i))
            # An omitted control limit is reported to the caller, never replaced with 0.
            values=[field(r,k) for k in ("min_p_mw","max_p_mw","min_q_mvar","max_q_mvar")] if not fault else [0,0,0,0]
            p=0 if ref else float(r.p_mw*r.scaling)
            d["generators"].append([len(unit),node(r.bus),int(ref),p,0,float(r.vm_pu),*values,*bid])
    for key,sign in (("load",1),("sgen",-1)):
        for i,r in _rows(active(net[key])):
            if (fault and sign<0) or (economic and present(r.get("controllable")) and r.controllable):
                raise ValueError(f"unsupported {key} {i} in {operation}")
            if any(field(r,f"const_{kind}_{pq}_percent",0) for kind in ("i","z") for pq in ("p","q")):
                raise ValueError(f"voltage-dependent load {i}")
            d["loads"].append([len(d["loads"])+1,node(r.bus),sign*r.p_mw*r.scaling,sign*r.q_mvar*r.scaling])
    for i,r in _rows(active(net.shunt)):
        if r.get("step_dependency_table",False):
            raise ValueError(f"shunt characteristic {i}")
        scale=float(r.step)*(buses.at[r.bus,"vn_kv"]/r.vn_kv)**2
        d["shunts"].append([len(d["shunts"])+1,node(r.bus),r.p_mw*scale,-r.q_mvar*scale])
    def ratio(r):
        if field(r,"tap_dependency_table",0) or present(r.get("tap2_changer_type")) or r.get("tap_at_star_point",False):
            raise ValueError(f"transformer characteristic {r.name}")
        pos=field(r,"tap_pos",0)-field(r,"tap_neutral",0)
        if pos==0:
            return 1
        if r.tap_side!="hv" or r.tap_changer_type!="Ratio" or field(r,"tap_step_degree",0):
            raise ValueError(f"transformer tap {r.name}")
        return 1+pos*field(r,"tap_step_percent")/100
    dev={}
    for kind,key,tab in [(1,"line","lines"),(2,"trafo","trafo"),(3,"trafo3w","trafo3w")]:
        for i,r in _rows(active(net[key])):
            tag=len(d[tab])+1
            dev[kind,i]=tag
            if field(r,"max_loading_percent",100)!=100:
                raise ValueError(f"non-nameplate loading limit {key} {i}")
            if kind==1:
                if field(r,"g_us_per_km",0) or field(r,"tdpf",0):
                    raise ValueError(f"line model {i}")
                row=[node(r.from_bus),node(r.to_bus),r.length_km,r.r_ohm_per_km,r.x_ohm_per_km,
                     r.c_nf_per_km,r.max_i_ka*r.df,r.parallel]
            else:
                sides=["hv","lv"] if kind==2 else ["hv","mv","lv"]
                if any(r["vn_"+s+"_kv"]!=buses.at[r[s+"_bus"],"vn_kv"] for s in sides):
                    raise ValueError(f"off-base winding {i}")
                if field(r,"df",1)!=1 or field(r,"parallel",1)!=1 or field(r,"power_station_unit",0):
                    raise ValueError(f"transformer factors {i}")
                row=[node(r[s+"_bus"]) for s in sides]
                if kind==2:
                    row+=[r.sn_mva,r.vk_percent,r.vkr_percent,ratio(r),r.shift_degree]
                else:
                    if r.get("loss_side","hv")!="hv":
                        raise ValueError(f"transformer loss side {i}")
                    row+=[r["sn_"+s+"_mva"] for s in sides]
                    row+=[r[z+"_"+s+"_percent"] for z in ["vk","vkr"] for s in sides]
                    row+=[ratio(r),r.shift_mv_degree,r.shift_lv_degree]
                row+=[r.pfe_kw,r.i0_percent]
            d[tab].append([tag,*map(float,row),1])
    for i,r in _rows(net.switch):
        kind={"b":0,"l":1,"t":2,"t3":3}[r.et]
        if field(r,"z_ohm",0)!=0:
            raise ValueError(f"nonideal switch {i}")
        if kind and (kind,r.element) not in dev:
            if r.element in net[["bus","line","trafo","trafo3w"][kind]].index:
                continue
            raise ValueError(f"switch {i} unknown element")
        target=node(r.element) if kind==0 else dev[kind,r.element]
        d["switches"].append([len(d["switches"])+1,node(r.bus),kind,target,int(r.closed)])
    return d,{"bus":{v:k for k,v in ids.items()},"equipment":{(k,v):i for (k,i),v in dev.items()},"generator":unit}


def from_pandapower(net,operation,*,breaker_ka=None):
    """Export a readable ledger, preserving source identifiers separately."""
    return _translate(net,operation,breaker_ka=breaker_ka)


def pandapower_study(net,operation="inspect",*,breaker_ka=None,binary=BINARY,equivalent=False,voltage_limits=None):
    """Attach only dedicated result tables. Keep all native model and result frames intact."""
    import pandas as pd
    if operation not in ("inspect","fault","dcopf","opf"):
        raise ValueError(operation)
    try:
        if operation!="inspect" and (voltage_limits is not None or equivalent):raise ValueError("inspect options")
        if operation=="inspect" and (voltage_limits is not None or len(active(net.ext_grid))>1 or
                any(c not in net.bus or net.bus[c].isna().any() for c in ("min_vm_pu","max_vm_pu"))):
            if equivalent:raise ValueError("signed equivalents require explicit ledger limits")
            from volt_distribution import distribution
            return distribution(net,binary,voltage_limits)
        return _study(net,operation,breaker_ka,binary,equivalent)
    except Exception as exc:
        for key in ("res_volt_bus","res_volt_equipment","res_volt_gen"):
            net[key]=pd.DataFrame()
        net["volt_status"]="ERROR"
        net["volt_diagnostic"]={"operation":operation,"detail":str(exc)}
        raise


def _study(net,operation,breaker_ka,binary,equivalent):
    import pandas as pd
    d,lookup=_translate(net,operation,breaker_ka=breaker_ka,packed=True,equivalent=equivalent)
    r=_call(d,"inspect-packed",binary) if isinstance(d,bytes) else invoke(d,operation,binary=binary)
    if isinstance(d,bytes):
        angle=float(active(net.ext_grid).va_degree.iloc[0])
        if angle:
            for item in r.get("buses",[]):item["va_deg"]=(item["va_deg"]+angle+180)%360-180
        r.update(reference_angle_deg=angle,signed_equivalent=bool(equivalent))
    frames={}
    if r.get("converged", True):
        data=[]
        for row in r.get("buses",[]):
            k=row.get("id",row.get("bus"))
            data.append(dict(row,original_bus=lookup["bus"][k]))
        volts={i:dict(vm_pu=vm,va_degree=va) for i,vm,va in r.get("physical_voltage",[])}
        for i,price in r.get("prices_per_mwh",[]):
            data.append(dict(original_bus=lookup["bus"][i],price_per_mwh=price,**volts.get(i,{})))
        frames["res_volt_bus"]=pd.DataFrame(data).set_index("original_bus")
        items=r.get("equipment",r.get("branches",[]))
        frames["res_volt_equipment"]=pd.DataFrame([
            dict(item,original_id=lookup["equipment"][item["kind"],item["id"]],
                 element=["bus","line","trafo","trafo3w"][item["kind"]]) for item in items])
        frames["res_volt_gen"]=pd.DataFrame([
            dict(item,element=lookup["generator"][item["id"]-1][0],
                 original_id=lookup["generator"][item["id"]-1][1]) for item in r.get("generators",[])])
    for key in ("res_volt_bus","res_volt_equipment","res_volt_gen"):
        net[key]=frames[key] if key in frames else pd.DataFrame()
    net["volt_status"]=r.get("status",r.get("mode","UNKNOWN"))
    net["volt_diagnostic"]={} if r.get("converged",True) else {
        "operation":operation,"status":net["volt_status"],"original_bus":lookup["bus"].get(r.get("bus"))}
    return r


def _rows(table):
    if len(table):
        columns=table.columns.tolist()
        for i,values in zip(table.index,zip(*(table[k].tolist() for k in columns))):
            row=_Record(zip(columns,values))
            row.name=i
            yield i,row


class _Record(dict):
    __getattr__=dict.__getitem__


def _columns(net,buses,limits,equivalent):
    """Read current columns on every call. Only the wire representation is transient."""
    import numpy as np
    import struct
    if not buses.index.is_unique:
        raise ValueError("bus.index: duplicate labels")
    def check(t,name,mask,field):
        bad=np.flatnonzero(mask)
        if len(bad):
            raise ValueError(f"{name}[{t.index[bad[0]]}].{field}: invalid or unsupported ({len(bad)} rows)")
    def col(t,name,k,default=None):
        if k not in t:
            if default is None:
                raise ValueError(f"{name}[{t.index[0]}].{k}: missing column")
            return np.full(len(t),default,dtype=float)
        a=t[k].to_numpy(dtype=float,na_value=np.nan)
        if default is not None and np.isnan(a).any():a=np.where(np.isnan(a),default,a)
        check(t,name,~np.isfinite(a),k)
        return a
    def node(t,name,k):
        at=buses.index.get_indexer(t[k])
        check(t,name,at<0,k)
        return at+1
    def seq(t,start=0):return np.arange(start+1,start+len(t)+1)
    def stack(blocks):return np.concatenate(blocks) if blocks else None
    if not len(buses):raise ValueError("bus: no active bus")
    kv=col(buses,"bus","vn_kv")
    lo=col(buses,"bus","min_vm_pu")
    hi=col(buses,"bus","max_vm_pu")
    check(buses,"bus",kv<=0,"vn_kv")
    check(buses,"bus",(lo<=0)|(hi<lo),"min_vm_pu/max_vm_pu")
    br=[limits.get(i,0) for i in buses.index] if limits else np.zeros(len(buses))
    nodes=np.column_stack((seq(buses),kv,lo,hi,br))
    generators=[]; unit=[]
    for key in ("ext_grid","gen"):
        t=active(net[key])
        if not len(t):continue
        ref=key=="ext_grid"
        flag="va_degree" if ref else "slack"
        if ref:
            if len(t)!=1:raise ValueError("reference bus count")
            col(t,key,flag)
        else:check(t,key,col(t,key,flag,0)!=0,flag)
        check(t,key,col(t,key,"reactive_capability_curve",0)!=0,"reactive_capability_curve")
        zeros=np.zeros(len(t))
        power=zeros if ref else col(t,key,"p_mw")*col(t,key,"scaling")
        generators.append(np.column_stack((seq(t,len(unit)),node(t,key,"bus"),zeros+int(ref),
            power,zeros,*(col(t,key,k) for k in ("vm_pu","min_p_mw","max_p_mw","min_q_mvar","max_q_mvar")))))
        unit.extend((key,i) for i in t.index)
    loads=[]; offset=0
    for key,sign in (("load",1),("sgen",-1)):
        t=active(net[key])
        if not len(t):continue
        for k in ("const_i_p_percent","const_i_q_percent","const_z_p_percent","const_z_q_percent"):
            if k in t:check(t,key,col(t,key,k,0)!=0,k)
        factor=sign*col(t,key,"scaling")
        loads.append(np.column_stack((seq(t,offset),node(t,key,"bus"),col(t,key,"p_mw")*factor,
                                      col(t,key,"q_mvar")*factor)))
        offset+=len(t)
    t=active(net.shunt)
    shunts=None
    if len(t):
        check(t,"shunt",col(t,"shunt","step_dependency_table",0)!=0,"step_dependency_table")
        idx=node(t,"shunt","bus")
        vn=col(t,"shunt","vn_kv")
        check(t,"shunt",vn<=0,"vn_kv")
        scale=col(t,"shunt","step")*(kv[idx-1]/vn)**2
        shunts=np.column_stack((seq(t),idx,col(t,"shunt","p_mw")*scale,-col(t,"shunt","q_mvar")*scale))
    dev={}; lines=trafo=None
    for kind,key in ((1,"line"),(2,"trafo")):
        t=active(net[key])
        if not len(t):continue
        def c(k,default=None):return col(t,key,k,default)
        def reject(k,mask):check(t,key,mask,k)
        reject("max_loading_percent",c("max_loading_percent",100)!=100)
        dev.update(((kind,i),label) for i,label in enumerate(t.index,1))
        if kind==1:
            for k in ("g_us_per_km","tdpf"):reject(k,c(k,0)!=0)
            f=node(t,key,"from_bus"); to=node(t,key,"to_bus")
            reject("from_bus/to_bus",kv[f-1]!=kv[to-1])
            length=c("length_km"); r=c("r_ohm_per_km"); cap=c("c_nf_per_km"); rating=c("max_i_ka")*c("df")
            for k,bad in (("length_km",length<=0),("r_ohm_per_km",(r<0)&(not equivalent)),("c_nf_per_km",(cap<0)&(not equivalent)),("max_i_ka/df",rating<0)):
                reject(k,bad)
            lines=np.column_stack((seq(t),f,to,length,r,c("x_ohm_per_km"),cap,rating,c("parallel"),np.ones(len(t))))
        else:
            f=node(t,key,"hv_bus"); to=node(t,key,"lv_bus")
            reject("vn_hv_kv",kv[f-1]!=c("vn_hv_kv"))
            reject("vn_lv_kv",kv[to-1]!=c("vn_lv_kv"))
            for k,x in (("df",1),("parallel",1),("power_station_unit",0),("tap_dependency_table",0),("tap_at_star_point",0)):
                reject(k,c(k,x)!=x)
            if "tap2_changer_type" in t:reject("tap2_changer_type",t.tap2_changer_type.notna().values)
            pos=c("tap_pos",0)-c("tap_neutral",0)
            tap=np.ones(len(t))
            if np.any(pos!=0):
                for k,x in (("tap_side","hv"),("tap_changer_type","Ratio")):
                    if k not in t:raise ValueError(f"trafo.{k}: required for tap")
                    reject(k,(pos!=0)&~t[k].eq(x).fillna(False).to_numpy(dtype=bool))
                reject("tap_step_degree",(pos!=0)&(c("tap_step_degree",0)!=0))
                if "tap_step_percent" not in t:raise ValueError("trafo.tap_step_percent: missing column")
                reject("tap_step_percent",(pos!=0)&t.tap_step_percent.isna().values)
                tap+=pos*c("tap_step_percent",0)/100
            kva=c("sn_mva"); pfe=c("pfe_kw"); i0=c("i0_percent")
            reject("pfe_kw/i0_percent",(pfe<0)|(kva*(np.abs(i0) if equivalent else i0)*.01<pfe*.001))
            trafo=np.column_stack((seq(t),f,to,kva,c("vk_percent"),c("vkr_percent"),tap,c("shift_degree"),pfe,i0,np.ones(len(t))))
    blocks=[struct.pack("<ddd",22003 if equivalent else 22001,float(net.sn_mva),float(net.f_hz))]
    for a,width in zip((nodes,stack(generators),stack(loads),lines,trafo,None,None,None,shunts),
                       (5,10,4,10,11,19,5,3,4)):
        if a is None:blocks.append(struct.pack("<dd",0,width))
        else:
            if a.shape[1]!=width:raise ValueError("equipment matrix width")
            blocks.extend((struct.pack("<dd",*a.shape),np.asarray(a,dtype="<f8").tobytes()))
    return b"".join(blocks),{"bus":dict(enumerate(buses.index,1)),"generator":unit,"equipment":dev}


def pandapower_batch(net,operation,profiles=None,*,threads=1,binary=BINARY):
    """Fixed-grid nominal MVA screening. An N-1 outage is one line or two-winding transformer.

    For timeseries, pass a DataFrame with load_p, load_q, source_p and optionally
    source_q, all relative to the base case. The original index labels each result.
    """
    import json,subprocess,tempfile,operator
    from pathlib import Path
    import numpy as np
    import pandas as pd
    threads=operator.index(threads)
    if operation not in ("n1","timeseries") or threads<1:
        raise ValueError("expected n1 or timeseries and positive threads")
    complex_grid=bool(len(net.switch) or len(net.trafo3w))
    if operation=="n1":
        if profiles is not None:raise ValueError("n1 takes one base case")
    else:
        columns=["load_p","load_q","source_p"]
        if not isinstance(profiles,pd.DataFrame) or list(profiles.columns) not in (columns,columns+["source_q"]) or not len(profiles):
            raise ValueError("expected nonempty profiles with load_p, load_q, source_p and optional source_q")
        values=profiles.to_numpy(dtype=float)
        bad=np.argwhere(~np.isfinite(values))
        if len(bad):
            i,j=bad[0]
            raise ValueError(f"profiles[{profiles.index[i]}].{profiles.columns[j]} must be finite")
    if complex_grid:
        if operation=="n1":
            return equipment_scenarios(net,(((tab,i),[(tab,i,False)]) for tab in ("line","trafo","trafo3w")
                                             for i in active(net[tab]).index),binary=binary)
        from volt_common import inspect_series
        if not profiles.index.is_unique:raise ValueError("duplicate snapshots")
        ledger,lookup=from_pandapower(net,"inspect")
        raw=inspect_series(ledger,profiles.to_csv(index=False,lineterminator="\n").encode(),binary=binary)
        if not isinstance(raw,list) or len(raw)!=len(profiles):raise ArithmeticError(("unavailable base topology",raw))
        rows=[_equipment_row(item,lookup,key) for item,key in zip(raw,profiles.index)]
        return dict(mode="equipment_timeseries",threads=1,count=len(rows),rows=rows,symbolic_builds=1,
                    converged=sum(r['converged'] for r in rows))
    ledger,lookup=from_pandapower(net,"inspect")
    case=invoke(ledger,"compile",binary=binary)
    names=[(tab,label) for tab in ("line","trafo") for label in active(net[tab]).index]
    if len(case["branch"])!=len(names):raise ValueError("branch mapping")
    for row,(tab,label) in zip(case["branch"],names):
        if row[10]!=1:raise ValueError(f"{tab}[{label}]: expected online branch")
    from contextlib import nullcontext
    tmp="/dev/shm" if Path("/dev/shm").is_dir() else None
    with tempfile.TemporaryDirectory(dir=tmp) if operation=="timeseries" else nullcontext() as folder:
        args=[str(binary),operation,"-","--threads",str(threads)]
        if operation=="timeseries":
            path=Path(folder)/"profiles.csv"
            profiles.to_csv(path,index=False,lineterminator="\n")
            args+=["--profiles",str(path)]
        p=subprocess.run(args,input=json.dumps(case,allow_nan=False,separators=(",",":")).encode(),capture_output=True,timeout=3600)
        if p.returncode:raise ValueError(p.stderr.decode(errors="replace").strip() or f"volt exit {p.returncode}")
        data=json.loads(p.stdout)
    labels=profiles.index if operation=="timeseries" else names
    if len(data["rows"])!=len(labels) or data["count"]!=len(labels):raise ValueError("scenario count")
    for i,(r,label) in enumerate(zip(data["rows"],labels),1):
        if r["id"]!=i:raise ValueError("unexpected scenario order")
        r["source"]=label
        if "bus" in r:r["original_bus"]=lookup["bus"][r["bus"]]
        if r.get("worst_branch"):r["worst_equipment"]=names[r["worst_branch"]-1]
        for issue in r.get("violations",[]):
            k=issue["id"]
            issue["source"]=names[k-1] if issue["code"]=="THERMAL_MVA" else ("bus",lookup["bus"][k])
    return data

def _equipment_row(item,lookup,tag):
    if not item.get("converged",True):
        return dict(item,source=tag,original_bus=lookup["bus"].get(item.get("bus")))
    for row in item["buses"]:row["original_bus"]=lookup["bus"][row["id"]]
    for row in item["equipment"]:
        row["element"]=("bus","line","trafo","trafo3w")[row["kind"]]
        row["original_id"]=lookup["equipment"][row["kind"],row["id"]]
    r=item["nominal_mva_check"]
    return dict(source=tag,converged=r["converged"],max_mismatch_pu=r["max_mismatch_pu"],
                limits_pass=item["limits_pass"],buses=item["buses"],equipment=item["equipment"],
                out_of_service=[(("bus","line","trafo","trafo3w")[k],lookup["equipment"][k,i]) for k,i in item["out_of_service"]])

def equipment_scenarios(net,changes,*,binary=BINARY):
    """Rebuild a private copy per switch action / complete asset outage."""
    from copy import deepcopy
    from pandapower.topology import unsupplied_buses
    rows=[]
    for tag,edits in changes:
        n=deepcopy(net)
        for tab,key,enabled in edits:
            if tab not in ("switch","line","trafo","trafo3w") or key not in n[tab].index:raise ValueError(("UNKNOWN_DEVICE",tab,key))
            if type(enabled) is not bool:raise TypeError("boolean switch/service state required")
            n[tab].at[key,"closed" if tab=="switch" else "in_service"]=enabled
        lost=sorted(unsupplied_buses(n))
        if lost:
            rows.append(dict(source=tag,status="ISLAND",converged=False,unsupplied=lost,original_bus=lost[0]))
            continue
        d,lookup=from_pandapower(n,"inspect")
        rows.append(_equipment_row(invoke(d,"inspect",binary=binary),lookup,tag))
    return dict(mode="equipment_scenarios",count=len(rows),rows=rows,threads=1,
                islands=sum(r.get("status")=="ISLAND" for r in rows),converged=sum(r['converged'] for r in rows))
