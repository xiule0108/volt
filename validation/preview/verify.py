"""Independently recompute the preview tables with the standard library."""
from pathlib import Path
from statistics import median
from stage import manifest,published,sha,root
from datetime import datetime,timedelta
import gzip,csv,hashlib,json,math
if not __debug__:raise SystemExit('Python assertions required')
run=root/'evidence/preview'
def log(name):
    return [json.loads(line) for line in (run/name).read_text().splitlines()]
def data(f):
    with gzip.open(f,'rt',newline='') as fd:
        yield from csv.reader(fd)
def check():
    proof=published()
    assert (run/'binary.sha256').read_text().split()[0]==proof
    receipt=json.loads((root/'evidence/preview-receipt.json').read_text())
    host=(run/'host.txt').read_text()
    assert 'run_id='+str(receipt['run_id']) in host and 'runner_arch=X64' in host and 'Linux ' in host and 'x86_64' in host
    assert receipt['result']=='success' and ('AuthenticAMD' in host or 'GenuineIntel' in host)
    inputs={str(p):sha(f) for p,f in manifest().items()}
    inputs['adapters/volt']=proof
    assert (run/'INPUTS.sha256').read_text()==''.join(inputs[p]+'  '+p+'\n' for p in sorted(inputs))
    names=set()
    for line in (run/'SHA256SUMS').read_text().splitlines():
        d,name=line.split('  ',1)
        f=(run/name).resolve()
        assert f.is_relative_to(run) and f not in names and sha(f)==d
        names.add(f)
    assert names=={f for f in run.rglob('*') if f.is_file() and f.name!='SHA256SUMS'}
    r=log('pairs.jsonl')
    assert r[-1]==dict(task='complete',failures=0) and len(r)==47
    report={}
    for nb,hours in [(2,24),(2,168),(100,24),(100,168),(2,8760)]:
        label=f'{nb}-{hours}'
        group=[x for x in r if (x.get('buses'),x.get('hours'))==(nb,hours)]
        assert [x['task']for x in group]==['plan','first','export']+['pair']*5+['audit']
        plan=run/f'plan-{label}.csv.gz'
        assert hashlib.sha256(gzip.decompress(plan.read_bytes())).hexdigest()==group[0]['plan']
        times=[a[0] for a in list(data(plan))[3:]]
        assert len(set(times))==len(times)==hours
        assert all(datetime.fromisoformat(b)-datetime.fromisoformat(a)==timedelta(hours=1) for a,b in zip(times,times[1:]))
        pairs=group[3:-1]
        a=group[-1]
        assert a['bus_hours']==nb*hours and max(a['vm'],a['deg'])<1e-7
        assert [q['index'] for q in pairs]==list(range(5)) and not group[1]['reused']
        assert [q['first'] for q in pairs]==['pypsa','volt','pypsa','volt','pypsa']
        for q in [group[1]]+pairs:
            assert q['reused']==(q['index']>=0) and q['plan']==group[0]['plan']
            assert q['line_diff']==q['limit_diff']==0 and min(q['pypsa_ns'],q['volt_ns'])>0
            assert max(q['vm_abs'],q['loading_abs'])<1e-7
        rows=list(data(run/f'rows-{label}.csv.gz'))[1:]
        assert [x[0] for x in rows]==times
        for x in rows:
            assert x[3:5]==x[7:9] and x[3] in ('True','False')
            assert max(abs(float(x[i])-float(x[i+4])) for i in [1,2])<1e-7
        overload=sum(bool(x[4]) for x in rows)
        assert all(q['overload_hours']==overload for q in pairs)
        report[label]=dict(pypsa_ms=median(q['pypsa_ns']for q in pairs)/1e6,
            volt_ms=median(q['volt_ns']for q in pairs)/1e6,
            paired_speed=median(q['pypsa_ns']/q['volt_ns'] for q in pairs),
            first_volt_ms=group[1]['volt_ns']/1e6,connect_ms=group[0]['connect_ns']/1e6,
            overloaded_hours=overload,vm_pu=a['vm'],angle_deg=a['deg'])
    s=log('storage.jsonl')
    assert [(q['case'],q['buses'],q['hours']) for q in s]==[('grid',100,168),('vary',100,168),('feeder',1000,168),('vary',1000,168)]
    storage=[]
    for q in s:
        assert q['objective_and_feasibility'] and min(q['original_s'],q['volt_s'])>0
        assert abs(q['original_cost']-q['volt']['cost'])/max(1,abs(q['original_cost']))<1e-8
        assert max(q['volt']['errors'].values())<1e-6
        rows=data(run/'storage'/f"{q['case']}-{q['buses']}-168.csv.gz")
        header,names,_=next(rows),next(rows),next(rows)
        indices={(a,b):i for i,(a,b) in enumerate(zip(header,names)) if a}
        assert len(indices)==len(header)-1
        soc=[(i,indices['volt_soc',b]) for (a,b),i in indices.items() if a=='host_soc']
        assert soc
        gaps=[max(abs(float(x[i])-float(x[j])) for i,j in soc)for x in rows]
        assert len(gaps)==168 and math.isclose(max(gaps),q['err']['soc'],abs_tol=1e-8)
        storage.append((q['buses'],q['case'],q['original_s']/q['volt_s'],max(gaps)))
    m=json.loads((run/'mcp.json').read_text())
    assert len(set(m['tools']))==8 and m['year']['steps']==8760 and m['year']['failures']==0
    assert m['base']['events']==m['restored']['events'] and m['changed']['violations']<m['base']['violations']
    assert m['missing']['limit_status']=='INCOMPLETE' and m['island']['failures']==1
    return dict(replay=report,storage=storage,mcp_calls=len(m['calls']),mcp_violations=m['year']['violations'])
if __name__=='__main__':print(json.dumps(check(),indent=2,allow_nan=False))
