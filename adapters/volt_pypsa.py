"""Use Volt on a fixed network or replay an existing PyPSA schedule."""
import math
from volt_common import BINARY, field, present, invoke, invoke_many


def _cases(n,snapshots,*,schedule=False,voltage_limits=None,reference_bus=None):
    """Snapshot-local inputs. Read time series once and preserve the requested order."""
    if not snapshots:
        raise ValueError("snapshot list is empty")
    if not n.snapshots.is_unique or any(isinstance(t,tuple) for t in snapshots) or getattr(n,"has_scenarios",False):
        raise ValueError("select one deterministic investment period")
    missing=n.snapshots.get_indexer(snapshots)<0
    if missing.any():
        raise KeyError(snapshots[missing.argmax()])
    for tab in ("links","transformers","stores","shunt_impedances","processes"):
        if len(getattr(n,tab,())):
            raise ValueError(f"unsupported PyPSA component {tab}")
    if not schedule and (len(n.storage_units) or len(n.global_constraints)):
        raise ValueError("solve intertemporal or system-wide constraints in PyPSA first, then replay")
    if not len(n.generators):
        raise ValueError("generator required")
    ids={key:i+1 for i,key in enumerate(n.buses.index)}
    class Record(dict):
        __getattr__=dict.__getitem__
    records={}
    series={}
    cache={}
    first={}
    def attr(table,name,col,default=None):
        key=(table,name,col)
        if key not in cache:
            vector=series[table].get(col)
            if vector is not None and name in vector.columns:
                if not vector.columns.is_unique or not vector.index.is_unique:
                    raise ValueError(f"{table}.{col}: duplicate time series labels")
                if len(snapshots)==1 and vector.index.equals(n.snapshots):
                    # Same snapshot selected for every component. Read one complete
                    # row per attribute rather than aligning each series separately.
                    if (table,col) not in first:
                        first[table,col]=vector.loc[snapshots[0]].to_dict()
                    value=first[table,col][name]
                    values=[float(value) if present(value) else math.nan]
                else:
                    values=vector[name].reindex(snapshots).to_numpy(dtype=float,na_value=math.nan).tolist()
                cache[key]=(values,None)
            else:
                if col=="p":
                    raise ValueError(f"missing dispatch {table} {name}")
                cache[key]=(None,field(records[table][name],col,default))
        values,constant=cache[key]
        value=constant if values is None else values[step]
        if not math.isfinite(value) and not (math.isnan(value) and col in ("p_set","ramp_limit_up","ramp_limit_down") and table=="generators"):
            raise ValueError(f"{snapshot}: {table}[{name}].{col} must be finite")
        return value
    def scheduled(table,name):
        return attr(table,name,"p")
    for tab in ("lines","generators","buses","loads","storage_units"):
        table=getattr(n,tab)
        if not table.index.is_unique:
            raise ValueError(f"{tab}.index: duplicate labels")
        series[tab]=getattr(n,tab+"_t")
        col=table.columns.tolist()
        rows={}
        if len(table):
            for name,values in zip(table.index,zip(*(table[k].tolist() for k in col))):
                row=Record(zip(col,values))
                row.name=name
                rows[name]=row
        records[tab]=rows
        if "active" in table and not table.active.all():
            raise ValueError(f"select the active {tab} first")
    refs=list(n.generators.index[n.generators.control=="Slack"])
    if reference_bus is None:
        if len(refs)!=1:
            raise ValueError("choose a reference_bus or mark one generator as Slack")
        reference_bus=n.generators.at[refs[0],"bus"]
    if reference_bus not in n.generators.bus.values:
        raise ValueError("reference bus must have a generator")
    if any(n.generators.bus.loc[j]!=reference_bus for j in refs):
        raise ValueError("conflicting reference controls")
    for step,snapshot in enumerate(snapshots):
        bus=[]; branch=[]; gen=[]; cost=[]
        base=100.0
        for name,b in records["buses"].items():
            if b.carrier!="AC" or b.v_nom<=0:
                raise ValueError(f"balanced AC bus required {name}")
            limits=voltage_limits or (b.v_mag_pu_min,b.v_mag_pu_max)
            lo,hi=map(float,limits)
            if not 0<lo<=hi<math.inf:
                raise ValueError(f"explicit voltage limits required at {name}")
            bus.append([ids[name],3 if name==reference_bus else 1,0.0,0.0,0.0,0.0,1,
                        attr("buses",name,"v_mag_pu_set",1.0),0,float(b.v_nom),1,hi,lo])
        for name,r in records["loads"].items():
            b=bus[ids[r.bus]-1]
            if r.sign!=-1: raise ValueError(f"nonstandard load sign {name}")
            b[2]+=attr("loads",name,"p_set")
            b[3]+=attr("loads",name,"q_set",0)
        if schedule:
            for name,r in records["storage_units"].items():
                if r.sign!=1: raise ValueError(f"storage sign {name}")
                b=bus[ids[r.bus]-1]
                b[2]-=scheduled("storage_units",name)
                b[3]-=attr("storage_units",name,"q_set",0)
        unit=[]
        for name,r in records["generators"].items():
            if r.sign!=1 or r.p_nom_extendable or r.committable:
                raise ValueError(f"provide a fixed continuous generator {name}")
            if not schedule:
                # PyPSA uses NaN for a free set point. A scheduled zero is binding too.
                fixed=any(not math.isnan(attr("generators",name,k,math.nan))
                          for k in ("p_set","ramp_limit_up","ramp_limit_down"))
                if (fixed or (step==0 and (field(r,"stand_by_cost",0)!=0 or
                        field(r,"e_sum_min",-math.inf)!=-math.inf or
                        field(r,"e_sum_max",math.inf)!=math.inf))):
                    raise ValueError(f"{snapshot}: schedule-dependent generator {name}: optimise in PyPSA, then replay")
            i=ids[r.bus]
            row=bus[i-1]
            lo=r.p_nom*attr("generators",name,"p_min_pu")
            hi=r.p_nom*attr("generators",name,"p_max_pu")
            p=scheduled("generators",name) if schedule else 0.5*(lo+hi)
            q=attr("generators",name,"q_set",0)
            if schedule and r.control=="PQ" and r.bus!=reference_bus:
                row[2]-=p
                row[3]-=q
                continue
            if row[1]==1: row[1]=2
            unit.append(name)
            gen.append([i,p,q,None,None,row[7],base,1,hi,lo])
            cost.append([2,0,0,3,attr("generators",name,"marginal_cost_quadratic",0),
                         attr("generators",name,"marginal_cost"),0])
        for name,line in records["lines"].items():
            f,t=ids[line.bus0],ids[line.bus1]
            kv=bus[f-1][9]
            if kv!=bus[t-1][9] or line.type!="" or line.s_nom_extendable:
                raise ValueError(f"explicit fixed same-voltage line required {name}")
            zbase=kv*kv/base
            rate=line.s_nom*attr("lines",name,"s_max_pu",1)
            if rate<=0: raise ValueError(f"{snapshot}: lines[{name}].s_max_pu or s_nom is unavailable")
            gs=line.g*kv*kv/2
            bus[f-1][4]+=gs
            bus[t-1][4]+=gs
            branch.append([f,t,line.r/zbase,line.x/zbase,line.b*zbase,rate,0,0,0,0,1,-360,360])
        yield snapshot,dict(version="2",baseMVA=base,bus=bus,branch=branch,gen=gen,gencost=cost),unit


def from_pypsa(n,snapshot,**kwargs):
    """Read one fixed, deterministic snapshot."""
    _,case,unit=next(_cases(n,[snapshot],**kwargs))
    return case,unit


def pypsa_study(n,snapshot,operation="dcopf",*,binary=BINARY,**kwargs):
    """Return labelled companion tables without modifying a PyPSA solution."""
    if operation not in ("dcopf","opf","solve","n1"):
        raise ValueError(operation)
    d,unit=from_pypsa(n,snapshot,schedule=operation in ("solve","n1"),**kwargs)
    r=invoke(d,operation,binary=binary)
    return _frames(n,snapshot,r,unit)


def _frames(n,snapshot,r,unit):
    import pandas as pd
    buses=pd.DataFrame(index=n.buses.index)
    generators=pd.DataFrame(index=unit)
    lines=pd.DataFrame(index=n.lines.index)
    if "prices_per_mwh" in r:
        buses["marginal_price"]=[price for i,price in r["prices_per_mwh"]]
        generators["p"]=[g["mw"] for g in r["generators"]]
        lines["p0"]=[a["from_mw"] for a in r["branches"]]
        lines["p1"]=[a["to_mw"] for a in r["branches"]]
    if "voltage" in r:
        buses["v_mag_pu"]=[v for i,v,a in r["voltage"]]
        buses["v_ang"]=[math.radians(a) for i,v,a in r["voltage"]]
    if "rows" in r:
        lines["status"]=[s["status"] for s in r["rows"]]
    return dict(snapshot=snapshot,buses=buses,generators=generators,lines=lines,volt=r)


def _run_many(n,snapshots,operation,binary,kwargs):
    selected=list(n.snapshots if snapshots is None else snapshots)
    if operation not in ("solve","dcopf"):
        raise ValueError(operation)
    units=[]
    def inputs():
        for label,case,unit in _cases(n,selected,schedule=operation=="solve",**kwargs):
            if not units:units.append(unit)
            if units[0]!=unit:raise ValueError(f"{label}: generator order changed")
            yield label,case
    for t,row in invoke_many(inputs(),operation,binary=binary):
        yield t,row,units[0]


def pypsa_batch(n,snapshots=None,operation="dcopf",*,binary=BINARY,**kwargs):
    """Independent DC dispatch or AC checks for a labelled sequence of snapshots."""
    return [_frames(n,t,r,u) for t,r,u in _run_many(n,snapshots,operation,binary,kwargs)]


def replay_pypsa(n,snapshots=None,*,binary=BINARY,**kwargs):
    """Recheck a previously scheduled dispatch. Retain the source IDs in diagnostics."""
    import pandas as pd
    rows=[]
    buses=n.buses.index.tolist()
    lines=n.lines.index.tolist()
    for t,r,_ in _run_many(n,snapshots,"solve",binary,kwargs):
        events=[]
        for v in r.get("violations",[]):
            names=lines if v["code"]=="THERMAL_MVA" else buses
            key=v["id"]-1
            events.append(dict(v,original_id=names[key] if 0<=key<len(names) else None))
        failed_bus=r.get("bus",0)
        rows.append({"snapshot":t,"status":r["status"],"supplied_limits_pass":r.get("safe",False),
                     "min_vm":r.get("min_vm"),"max_loading":r.get("max_loading"),
                     "violations":events,"rated":r.get("rated"),"active":r.get("active"),
                     "diagnostic_bus":buses[failed_bus-1] if 0<failed_bus<=len(buses) else None})
    return pd.DataFrame(rows).set_index("snapshot")

def optimize_storage(n,snapshots=None,*,initial=None,command=None):
    """Solve a fixed-capacity chronological DC dispatch with labelled results."""
    from volt_storage import optimize_storage as solve
    return solve(n,snapshots,initial=initial,command=command)
