"""Private stdio workbench. A process owns its scenarios and edits copies only."""
import copy,hashlib,json,math,os,secrets,stat,threading
from pathlib import Path
from typing import Literal
from mcp.server.fastmcp import FastMCP
from volt_common import invoke,inspect_series,_pipe,BINARY

server=FastMCP("Volt")
root=Path(os.environ.get("VOLT_CASES",Path(__file__).resolve().parent/"examples")).resolve(strict=True)
cases={p.name for p in root.iterdir() if p.suffix.lower() in (".json",".csv",".m") and p.is_file() and not p.is_symlink()}
work={}
lock=threading.RLock()
# tab -> field -> column, engineering unit, lower bound, strict lower bound
FIELDS={
 "lines":{"limit_ka":(7,"kA",0,True),"length_km":(3,"km",0,True),"r_ohm_km":(4,"ohm/km",0,False),
          "x_ohm_km":(5,"ohm/km",None,False),"in_service":(9,"bool",0,False)},
 "trafo":{"sn_mva":(3,"MVA",0,True),"tap_ratio":(6,"pu",0,True),"in_service":(10,"bool",0,False)},
 "trafo3w":{"tap_ratio":(13,"pu",0,True),"in_service":(18,"bool",0,False)},
 "generators":{"p_mw":(3,"MW",None,False),"vm_pu":(5,"pu",0,True),"max_mw":(7,"MW",None,False)},
 "loads":{"p_mw":(2,"MW",None,False),"q_mvar":(3,"Mvar",None,False)},
 "switches":{"closed":(4,"bool",0,False)}}
def read(name):
    if name not in cases or Path(name).name!=name:raise ValueError('CASE_OUTSIDE_CATALOG')
    fd=os.open(root/name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        meta=os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode) or meta.st_size>32<<20:raise ValueError("CASE_SIZE")
        raw=f.read((32<<20)+1)
    if len(raw)>32<<20:raise ValueError('CASE_SIZE')
    return raw,hashlib.sha256(raw).hexdigest()

def check(token,version):
    if token not in work:raise ValueError("UNKNOWN_SCENARIO")
    r=work[token]
    if version!=r["version"] or read(r["case"])[1]!=r["sha"]:raise ValueError("STALE_MODEL")
    return r

@server.tool()
def list_grids() -> list[str]:
    """List names from the local operator's trusted directory."""
    return sorted(cases)

@server.tool()
def evaluate_grid(case:str,operation:Literal["inspect","fault","solve","n1","opf","dcopf"],
                  load_factor:float=1.,line_factor:float=1.) -> dict:
    """Evaluate an approved base case. Scale demand and ampacity on an ephemeral copy."""
    raw,sha=read(case)
    if not 0<=load_factor<=5 or not 0<line_factor<=5:raise ValueError("FACTOR_RANGE")
    data=json.loads(raw) if case.endswith('.json') else None
    if load_factor!=1 or line_factor!=1:
        if not isinstance(data,dict) or "nodes" not in data:raise ValueError("LEDGER_REQUIRED")
        for row in data.get("loads",[]):row[2]*=load_factor;row[3]*=load_factor
        for row in data.get("lines",[]):row[7]*=line_factor
    if operation in ("n1","solve") and (case.endswith(".csv") or (data and "nodes" in data)):
        data=invoke(data,'compile') if data else _pipe([str(BINARY),'compile','-'],raw)
    result=invoke(data,operation) if data else _pipe([str(BINARY),operation,'-']+(['--ledger'] if case.endswith('.csv') and operation in ('opf','dcopf') else []),raw)
    return dict(case=case,sha256=sha,operation=operation,load_factor=load_factor,line_factor=line_factor,result=result)

@server.tool()
def open_scenario(case:str) -> dict:
    """Open one trusted JSON equipment ledger. Inspect stable IDs and units before editing."""
    raw,sha=read(case)
    if not case.endswith(".json"):raise ValueError("JSON_LEDGER_REQUIRED")
    d=json.loads(raw)
    if not isinstance(d,dict) or 'nodes' not in d:raise ValueError("JSON_LEDGER_REQUIRED")
    invoke(d,'compile')
    ids={tab:[r[0] for r in d.get(tab,[])] for tab in FIELDS}
    token=secrets.token_hex(12)
    with lock:
        if len(work)>=24:raise ValueError("CLOSE_SCENARIO")
        work[token]=dict(case=case,sha=sha,version=0,data=d,history=[])
    return dict(scenario=token,version=0,original_sha256=sha,device_counts={k:len(a) for k,a in ids.items()},
                devices={k:a[:100] for k,a in ids.items()},fields={k:{f:a[1] for f,a in tab.items()} for k,tab in FIELDS.items()})

@server.tool()
def device_rows(scenario:str,version:int,table:str,offset:int=0,count:int=25) -> dict:
    """Read up to 100 original IDs with the current editable engineering quantities."""
    if table not in FIELDS or not 0<=offset or not 1<=count<=100:raise ValueError('TABLE_OR_RANGE')
    with lock:
        rows=check(scenario,version)['data'].get(table,[])
        return dict(table=table,total=len(rows),offset=offset,rows=[dict(id=r[0],buses=r[1:1+dict(lines=2,trafo=2,trafo3w=3).get(table,1)],**{k:r[a[0]] for k,a in FIELDS[table].items()}) for r in rows[offset:offset+count]])

@server.tool()
def edit_device(scenario:str,version:int,table:str,device_id:int,field:str,value:float,unit:str) -> dict:
    """Edit a named quantity on a copy. Use the exact unit from open_scenario. Return a new revision."""
    with lock:
        r=check(scenario,version)
        if field not in FIELDS.get(table,{}):raise ValueError("UNKNOWN_FIELD")
        j,u,low,strict=FIELDS[table][field]
        if unit!=u:raise ValueError("UNIT_REQUIRED "+u)
        if not math.isfinite(value) or (low is not None and (value<low or (strict and value==low))) or (u=='bool' and value not in (0,1)):raise ValueError('VALUE_RANGE')
        d=copy.deepcopy(r["data"])
        row=next((x for x in d.get(table,[]) if x[0]==device_id),None)
        if row is None:raise ValueError("UNKNOWN_DEVICE")
        if table=="generators" and field=="p_mw" and row[2]==1:raise ValueError("SLACK_BALANCES_NETWORK")
        if len(r["history"])>=128:raise ValueError("UNDO_REQUIRED")
        old=row[j];row[j]=value
        invoke(d,'compile')
        r["history"].append((table,device_id,j,old))
        r["data"]=d;r["version"]+=1
        return dict(version=r["version"],table=table,id=device_id,field=field,old=old,value=value,unit=u)

@server.tool()
def undo_edit(scenario:str,version:int) -> dict:
    """Reverse exactly one edit on this scenario; the version remains monotone."""
    with lock:
        r=check(scenario,version)
        if not r["history"]:raise ValueError("EMPTY_HISTORY")
        table,i,j,value=r["history"].pop()
        r["data"]=copy.deepcopy(r["data"])
        next(x for x in r["data"][table] if x[0]==i)[j]=value
        r['version']+=1
        return dict(version=r['version'],table=table,id=i,remaining=len(r["history"]))

@server.tool()
def run_scenario(scenario:str,version:int,operation:Literal["inspect","fault","opf","dcopf","series"]="inspect",
                 load_factors:list[float]|None=None,offset:int=0,count:int=25) -> dict:
    """Inspect one state or up to 8760 ordered hourly demand factors. Index 0 is the first hour. Return paged violations with original IDs."""
    with lock:
        r=check(scenario,version);d=r['data'];name=r['case'];sha=r['sha']
    if offset<0 or not 1<=count<=100:raise ValueError('PAGE_RANGE')
    if operation!='series' and load_factors is not None:raise ValueError('SERIES_ONLY')
    if operation in ('fault','opf','dcopf'):return dict(version=version,case=name,report=invoke(d,operation))
    if operation=='series':
        if not load_factors or len(load_factors)>8760 or any(not 0<=x<=5 for x in load_factors):raise ValueError("PROFILE_RANGE")
        csv='load_p,load_q,source_p\n'+''.join(f'{x},{x},1\n' for x in load_factors)
        rows=inspect_series(d,csv.encode())
        if isinstance(rows,dict):return dict(version=version,case=name,base_failure=rows)
        if len(rows)!=len(load_factors):raise ArithmeticError('SCENARIO_COUNT')
    else:rows=[invoke(d,'inspect')]
    issues=[];errors=[];missing=set();peak=0.;worst=None
    bus={q[0]:q for q in d['nodes']}
    for i,x in enumerate(rows):
        if not x.get("converged",True):
            errors.append(dict(step=i,code=x['status'],bus=x.get('bus')));continue
        cert=x['nominal_mva_check']
        if not cert['converged']:errors.append(dict(step=i,code=cert['status']));continue
        if cert['max_mismatch_pu']>=peak:
            peak=cert['max_mismatch_pu'];worst=dict(step=i,p_bus=cert['p_bus'],q_bus=cert['q_bus'])
        for a in x['buses']:
            b=bus[a['id']]
            if not b[2]<=a['vm_pu']<=b[3]:issues.append(dict(step=i,table='nodes',id=a['id'],value=a['vm_pu'],unit='pu',bounds=b[2:4]))
        for a in x['equipment']:
            table=('nodes','lines','trafo','trafo3w')[a['kind']]
            if a['within_limit'] is None:missing.add((table,a['id']))
            elif not a['within_limit']:
                issues.append(dict(step=i,table=table,id=a['id'],winding=a['winding'],loading_percent=a['loading_percent'],
                     from_ka=a['from_ka'],to_ka=a['to_ka'],from_mva=a['from_mva'],to_mva=a['to_mva']))
        if not x['slack_in_range']:issues.append(dict(step=i,table='generators',code='SLACK_MW',id=next(q[0] for q in d['generators'] if q[2]==1),mw=x['slack_mw']))
        for unit in d['generators']:
            if not unit[2] and not unit[6]<=unit[3]<=unit[7]:issues.append(dict(step=i,table='generators',id=unit[0],code='GEN_MW'))
        if not x["limits_pass"] and not missing and (not issues or issues[-1]['step']!=i):
            issues.append(dict(step=i,code='COMPILED_LIMIT',detail=cert.get('violations',[])))
    with lock:check(scenario,version)
    return dict(case=name,version=version,original_sha256=sha,steps=len(rows),failures=len(errors),failure_rows=errors[:count],
            missing_limits=sorted(missing),limit_status='FAILED' if errors else 'INCOMPLETE' if missing else 'VIOLATION' if issues else 'PASS',
            peak_residual_pu=peak if worst else None,worst=worst,violations=len(issues),offset=offset,events=issues[offset:offset+count])

@server.tool()
def close_scenario(scenario:str) -> dict:
    """Discard one private scenario including its undo history."""
    with lock:
        if work.pop(scenario,None) is None:raise ValueError('UNKNOWN_SCENARIO')
    return dict(closed=True)

if __name__=='__main__':server.run(transport="stdio")
