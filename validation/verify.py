"""Offline review of RC6 measured comparisons. Python 3.10+, standard library."""
from pathlib import Path
from statistics import median
from collections import Counter
from itertools import permutations
import csv, gzip, hashlib, json, math, sys
ROOT=Path(__file__).resolve().parents[1]
E=ROOT/'evidence'
V5='f20032f8df62d22066e80f1a64b80352046d3ae6909320028246c74b911d3760'
FEEDERS=('simple_four_bus_system','create_cigre_network_mv','mv_oberrhein')
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def table(p):
    with (gzip.open(p,'rt') if p.suffix=='.gz' else p.open()) as f:return list(csv.DictReader(f))
def rows(p):return [json.loads(line) for line in p.read_text().splitlines()]
def check_manifest(p,base=None):
    base=base or p.parent
    records=p.read_text().splitlines()
    seen=set()
    for line in records:
        h,name=line.split('  ',1)
        q=(base/name).resolve()
        assert q not in seen and q.is_relative_to(base.resolve()) and q.is_file() and digest(q)==h,name
        seen.add(q)
    assert seen
def proof(file):
    a=json.loads(file.read_text())['actions']
    tasks=[q for q in a if q['targetLabel']=='//:volt_proved']
    assert all(q['exitCode']==0 for q in tasks)
    assert {'RattlePublish','RattleTheorem','RattleVerdict'}<={q['mnemonic'] for q in tasks}
    return next(q['outputs'][0]['digest'] for q in tasks if q['mnemonic']=='RattlePublish')
def voltages(loc):
    n=0
    v=t=0.
    for key in (9,14,30,57,118,300,1354,2869,9241):
        name='case'+str(key)+('pegase' if key>=1354 else '')
        a=table(loc/'per_bus'/(name+'.csv'))
        assert len(a)==len({x['bus'] for x in a})==key
        n+=key
        for x in a:
            dv=abs(float(x['volt_vm'])-float(x['pp_vm']))
            dt=abs((float(x['volt_va_deg'])-float(x['pp_va_deg'])+180)%360-180)
            assert dv<1e-7 and dt<1e-7
            v=max(v,dv)
            t=max(t,dt)
    return dict(n=n,vm=v,deg=t)
def mutations(e):
    a=rows(e/'mutations.jsonl')
    by={r['name']:r for r in a}
    assert len(a)==len(by)==12 and all(r['passed'] for r in a)
    baseline=next(x for x in rows(e/'baseline/mutations.jsonl') if x['name']=='wrong_index')
    assert baseline['build']==baseline['runtime']==0 and baseline['delta_ka']>.29
    for name in ('wrong_index','wrong_row','empty','swapped','equality','duplicate','scale'):
        r=by[name]
        log=(e/'mutations'/(name+'.log')).read_text()
        assert r['build']!=0 and 'has goals' in log and r['expect']=='proof'
        if name in ('wrong_index','wrong_row','swapped','empty'):
            assert 'verified-terminals' in log
            assert ('clause-complete' if name=='empty' else 'clause-order') in log
    for key,msg in [('missing','SCENARIO_ORDER'),('repeat','SCENARIO_ORDER'),
                    ('orientation','DEVICE_ORIENTATION'),('bypass','DEVICE_ENDPOINTS')]:
        r=by[key]
        assert r['build']==0 and r['runtime']!=0 and msg in r['detail']
    r=by['wrong_output']
    assert r['build']==r['runtime']==0 and r['delta_ka']>.27
    return dict(rc5_ka=baseline['delta_ka'],proof=7,runtime=4,external=1,output_ka=r['delta_ka'])
def local():
    check_manifest(E/'sources.sha256',ROOT)
    p=proof(E/'actions.json')
    assert int(p['sizeBytes'])<=1350000
    if (E/'volt').exists():assert digest(E/'volt')==p['hash']
    assert proof(ROOT/'validation/fixtures/rc5_actions.json')['hash']==V5
    g=(E/'checks.tsv').read_text().strip().splitlines()
    assert len(g)==len(set(g))==14 and all(q.endswith('\t0') for q in g)
    for name,total in [('ledger',12),('switches',175),('dispatch',260)]:
        a=rows(E/(name+'.jsonl'))
        assert len(a)==total and all(z['passed'] for z in a)
    for name in ('stress_linear','stress_pp'):assert rows(E/(name+'.jsonl'))[-1]['complete']
    for x in rows(E/'ledger.jsonl'):
        b=table(E/'ledger'/(x['name']+'.csv.gz'))
        assert len(b)==x['buses']
        assert all(abs(float(z['vm_pu'])-float(z['vm_pu_pp']))<1e-7 and
                   abs((float(z['va_deg'])-float(z['va_degree'])+180)%360-180)<1e-7 for z in b)
    a=rows(E/'fault.jsonl')
    assert [r['nodes'] for r in a]==[32,2047,2048,2049,4096]
    for x in a:
        n=x['nodes']
        b=table(E/'fault'/f'{n}.csv.gz')
        assert [int(z['bus']) for z in b]==list(range(n))
        assert all(abs(float(q['volt_ka'])-float(q[k]))<1e-7 for q in b for k in ('factor_ka','inverse_ka'))
    a=rows(E/'stress_linear.jsonl')
    small=[x for x in a if x.get('test')=='uniform']
    assert [x['i'] for x in small]==list(range(512)) and max(x['delta_mw'] for x in small)<1e-4
    large=[x for x in a if x.get('test')=='large']
    assert len(large)==3 and all(x['balance']<1e-8 and x['flow']<1e-5 for x in large)
    a=rows(E/'dispatch.jsonl')
    assert [x['index'] for x in a[:256]]==list(range(256))
    assert all(x['method']=='INTERIOR_POINT' for x in a[256:])
    assert all(x['mw']<.01 and x['flow']<1e-6 and x['reordered_mw']<1e-5 and x['kkt']<1e-10 for x in a[:256])
    return dict(binary=p['hash'],bytes=int(p['sizeBytes']),buses=voltages(E),mutation=mutations(E),
                holdout_mw=max(x['mw'] for x in a[:256]),order_mw=max(x['reordered_mw'] for x in a[:256]),
                analytical_mw=max(x['delta_mw'] for x in small))
def inputs(folder,binary):
    check_manifest(folder/'SHA256SUMS')
    host=(folder/'host.txt').read_text()
    assert 'x86_64' in host and 'runner_arch=X64' in host
    assert ('AuthenticAMD' in host or 'GenuineIntel' in host) and 'QEMU' not in host
    assert (folder/'binaries.sha256').read_text().splitlines()==[V5+'  /input/pkg/volt5',binary+'  /input/pkg/volt']
    for line in (folder/'INPUTS.sha256').read_text().splitlines():
        h,name=line.split('  ',1)
        if name in ('pkg/volt','pkg/volt5'):
            assert h==(binary if name=='pkg/volt' else V5)
            continue
        paths=[ROOT/'validation/fixtures'/folder.name/name,ROOT/name,ROOT/'validation'/name,
               ROOT/'validation/native'/Path(name).name,ROOT/'adapters'/Path(name).name]
        specific={'pkg/actions.json':'evidence/actions.json','pkg/actions5.json':'validation/fixtures/rc5_actions.json',
                  'rc5_distribution.py':'validation/fixtures/rc5_distribution.py','.github/workflows/measure.yml':'validation/native/workflow.yml'}
        if name in specific:paths.append(ROOT/specific[name])
        assert any(f.is_file() and digest(f)==h for f in paths),(folder,name)
    return next(line.split(':',1)[1].strip() for line in host.splitlines() if line.startswith('Model name'))
def feeders(folder):
    items=rows(folder/'feeders.jsonl')
    assert len(items)==157 and items[-1]['task']=='complete'
    controls=rows(folder/'controls.jsonl')
    assert len(controls)==96 and controls[-1]['task']=='complete'
    raw=rows(folder/'pp_pairs.jsonl')
    assert len(raw)==84 and all(r['passed'] for r in raw)
    assert len({r['name'] for r in raw if r['task']=='coverage'})==12
    tol=rows(folder/'tolerance.jsonl')
    assert {(r['pp_mva'],r['volt_pu']) for r in tol}=={(p,v)for p in (1e-9,1e-10,1e-12)for v in (1e-9,1e-10,1e-12)}
    assert all(r['passed'] for r in tol if r['pp_mva']==r['volt_pu'])
    result={}
    def check(q):
        assert q['passed'] and max(q['vm'],q['deg'])<1e-7 and max(q['all_ka'],q['all_mva'],q['pct'])<1e-6
    for name in FEEDERS:
        c=[x for x in controls if x.get('case')==name and x['task']=='change']
        assert [x['index'] for x in c]==list(range(24))
        for x in c:check(x)
        v=[x for x in raw if x['task']=='pair' and x['name']==name]
        assert [x['index'] for x in v]==list(range(5))
        d={'protocol':median(x['original_ns']/x['volt_ns'] for x in v)}
        for variant in ('original','edited'):
            groups=[x for x in items if x['task']=='fresh' and x['variant']==variant and x['case']==name]
            assert [x['index'] for x in groups]==list(range(-1,18))
            assert Counter(tuple(x['order'])for x in groups[1:])==Counter({q:3 for q in permutations(('pp','rc5','rc6'))})
            for x in groups:
                for q in x['checks'].values():check(q)
                assert x['pp_mva']==(1e-9 if variant=='original' else 1e-10)
            ns=[x['ns'] for x in groups[1:]]
            assert all(min(q.values())>0 for q in ns)
            speed=[q['pp']/q['rc6'] for q in ns]
            d[variant]=dict(ms=[median(x[key]for x in ns)/1e6 for key in ('pp','rc5','rc6')],
                       old=median(x['pp']/x['rc5'] for x in ns),speed=median(speed),wins=sum(t>1 for t in speed),
                       vs5=median(x['rc5']/x['rc6'] for x in ns),slowest=min(speed),fastest=max(speed))
        for key in ('rc5','rc6'):
            stages=[x['ns'] for x in items if x['task']=='profile' and x['case']==name and x['key']==key]
            assert len(stages)==7
            d[key]={a:median(q[a] for q in stages)/1e6 for a in stages[0]}
        result[name]=d
    return result
def markets(folder):
    mp=rows(folder/'market.jsonl')
    assert mp[0]['version']=='8.1' and mp[1]['passed'] and mp[-1]['task']=='complete'
    a=[q for q in mp if q['task']=='market']
    assert len(a)==40 and all(q['primary_pass'] and max(q['kkt'])<1e-10 for q in a)
    assert all(q['raw_pg_pass']==(q['mw']<.01) and q['passed']==q['raw_pg_pass'] for q in a)
    r={}
    for op in ('dcopf','opf'):
        for case in ('case9','case9_limit','case118','case1354pegase'):
            z=[q for q in a if q['op']==op and q['name']==case]
            assert [q['index'] for q in z]==list(range(5))
            assert abs(max(abs(p[1]-p[2]) for p in z[0]['pg'])-z[0]['mw'])<1e-7
            if case!='case1354pegase':
                assert all(q['passed'] for q in z)
            else:
                r[op]=dict(raw_max_mw=max(q['mw'] for q in z),
                       raw_matches=sum(q['raw_pg_pass'] for q in z),
                       speed=median(q['original_ns']/q['volt_ns'] for q in z))
    return r
def ties(folder):
    a=rows(folder/'ties.jsonl')
    if folder.name=='native1':
        assert not a and 'error: assert' in (E/'runs/native1-excerpt.txt').read_text()
        return {'status':'reference_failed'}
    assert a[-1]['task']=='complete'
    trials=[q for q in a if q['task']=='pair']
    assert [q['index'] for q in trials]==list(range(-1,12))
    for q in trials:
        assert q['passed'] and q['factor']==1 and q['attempts']==1
        assert q['policy_gap_mw']<.01 and q['policy_flow_mw']<.01
        assert q['cost_error']<1e-3 and q['price_error']<1e-3 and max(q['kkt'])<1e-10
    trials=trials[1:]
    for i in range(4):assert Counter(q['order'][i] for q in trials)==Counter({1:3,2:3,3:3,4:3})
    v=trials[0]
    p=v['pg']
    assert len(p)==260 and len(v['price'])==1354 and len(v['flow'])==1991
    def gap(i,j):return max(abs(x[i]-x[j]) for x in p)
    for i in range(2,6):
        assert all(x[6]-1e-6<=x[i]<=x[7]+1e-6 for x in p)
        assert abs(sum((x[i]-x[1])**2 for x in p)-v['move2'][i-2])<1e-5
        assert abs(sum(x[i]-x[2] for x in p))<1e-6
    assert abs(gap(2,3)-v['original_gap_mw'])<1e-7 and abs(gap(2,5)-v['raw_gap_mw'])<1e-7
    assert abs(gap(4,5)-v['policy_gap_mw'])<1e-7
    assert max(abs(x[1]-x[2]) for x in v['price'])<1e-3
    assert max(abs(x[2]-x[3]) for x in v['flow'])<.01
    assert all(max(abs(x[2]),abs(x[3]))<=x[4]+1e-5 for x in v['flow'] if x[4]>0)
    controls=[r for r in a if r['task']=='holdout']
    assert {r['name'] for r in controls}=={'reverse','low','high','anchor','case2869pegase','case9241pegase'}
    assert len(controls)==6 and all(r['passed'] and r['mw']<.01 and r['flow']<.01 and r['balance']<1e-8 and
               r['tie_residual']<1e-10 and r['factor']==1 and r['attempts']==1 for r in controls)
    assert next(r['order_mw'] for r in controls if r['name']=='reverse')<1e-6
    sens=[r for r in a if r['task']=='sensitivity']
    assert len(sens)==4 and all(r['success'] and r['cost_error']<.001 for r in sens)
    issued=next(r for r in a if r['task']=='issued_plan')
    assert issued['mw']<1e-6 and issued['balance']<1e-8
    scales={q['factor']:q for q in rows(folder/'scale.jsonl') if q['task']=='conditioning'}
    assert len(scales)==8 and scales[1]['ok'] and max(scales[1]['final'])<1e-10
    audit={r['test']:r for r in a if r['task']=='audit'}
    if folder.name=='native3':
        assert audit['as_issued']['accepted']
        assert not audit['extra_mw']['accepted'] and abs(audit['extra_mw']['net_imbalance_mw']-1)<1e-6
        bad=audit['same_total_bounds']
        assert not bad['accepted'] and abs(bad['net_imbalance_mw'])<1e-6 and abs(bad['generator_violation_mw']-10)<1e-6
    return dict(old_mw=gap(2,3),raw_mw=gap(2,5),matched_mw=gap(4,5),worst=v['worst'],
        change2=v['move2'],savings=1-v['move2'][3]/v['move2'][1],price=max(q['price_error'] for q in trials),
        cost=max(q['cost_error'] for q in trials),flow=max(q['policy_flow_mw'] for q in trials),
        timing_ms=[median(q['ns'][i] for q in trials)/1e6 for i in range(4)],
        speed=median(q['ns'][2]/q['ns'][3] for q in trials),
        vs5=median(q['ns'][1]/q['ns'][3] for q in trials),issued_mw=issued['mw'],
        max_holdout_mw=max(r['mw']for r in controls),max_sensitivity_mw=max(r['gap_mw'] for r in sens))
def latency(folder):
    d=rows(folder/'latency.jsonl')
    assert len(d)==364 and d[0]['enabled'] and d[-1]['task']=='complete'
    out={}
    for name in ('fresh','reuse'):
        a=[q for q in d if q.get('scenario')==name]
        assert [x['index'] for x in a]==list(range(-1,180))
        a=a[1:]
        assert Counter(tuple(q['order'])for q in a)==Counter({q:30 for q in permutations(('pp','rc5','rc6'))})
        z={}
        for key in ('pp','rc5','rc6'):
            r=sorted([q['result'][key] for q in a],key=lambda q:q['ns'])
            if key!='pp':
                assert all(max(q['max_deg'],q['max_vm'])<1e-7 and max(q['max_ka'],q['max_loading'])<1e-6 for q in r)
            t=[q['ns']/1e6 for q in r]
            z[key]=dict(median=median(t),p95=t[170],p99=t[178],peak=t[-1],
                        peak_gc2_ms=sum(v[1] for v in r[-1]['collections'] if v[0]==2)/1e6)
        speed=[q['result']['pp']['ns']/q['result']['rc6']['ns'] for q in a]
        z['wins']=sum(v>1 for v in speed)
        z['speed']=median(speed)
        assert z['speed']>1
        out[name]=z
    return out

def audit():
    out={'local':local()}
    for name in ('native1','native2','native3'):
        folder=E/name
        out[name]=dict(cpu=inputs(folder,out['local']['binary']),feeders=feeders(folder),
                       markets=markets(folder),ties=ties(folder))
        assert all(x['original']['speed']>1 and x['edited']['speed']>1 for x in out[name]['feeders'].values())
    out['native4']=dict(cpu=inputs(E/'native4',out['local']['binary']),latency=latency(E/'native4'))
    receipts=json.loads((E/'runs/receipts.json').read_text())
    assert [r['folder'] for r in receipts]==['native1','native2','native3','native4']
    assert [r['result'] for r in receipts]==['failure','success','success','success']
    for x in receipts:
        assert 'run_id='+str(x['run_id']) in (E/x['folder']/'host.txt').read_text()
    return out
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Enable Python assertions')
    check_manifest(ROOT/'SHA256SUMS')
    out=audit()
    assert out==json.loads((E/'summary.json').read_text())
    print('Verified archive, proof receipt, mutations and numerical comparisons.',out['local'])
    for tag,q in list(out.items())[1:]:
        print(tag,q['cpu'])
        if 'latency' in q:
            print('Latency, 179 buses',q['latency'])
            continue
        for k,t in q['feeders'].items():print(k,'pairwise median PP / RC6',round(t['original']['speed'],3))
        print('Raw PG comparisons on case1354pegase',q['markets'])
        print('Matched rule',q['ties'].get('matched_mw',q['ties'].get('status')))
