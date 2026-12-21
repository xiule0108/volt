import copy,json
from pathlib import Path
import pandas as pd,numpy as np
from reference import equipment
from volt_pandapower import equipment_scenarios,pandapower_batch
from ledger_cases import compare,native
def fresh():
    d=json.loads(Path('study/examples/substation.json').read_text())
    d['trafo3w'][0][16:18]=[12,.15]
    n=equipment(d)
    for k,v in zip(('min_p_mw','max_p_mw','min_q_mvar','max_q_mvar'),d['generators'][0][6:10]):n.ext_grid[k]=float(v)
    return n
def check(n,r):
    native(n)
    lost=sorted(n.res_bus.index[n.res_bus.vm_pu.isna()].tolist())
    if lost:
        assert not r['converged'] and lost==r['unsupplied'],(lost,r)
        return dict(lost=lost,passed=True)
    assert r['converged'],r
    n['res_volt_bus']=pd.DataFrame(r['buses']).set_index('original_bus')
    n['res_volt_equipment']=pd.DataFrame(r['equipment'])
    return compare(n)
n=fresh()
h=np.arange(168)
p=pd.DataFrame(dict(load_p=.98+.12*np.sin(h/5),load_q=.95+.1*np.cos(h/6),source_p=1.),index=h+1000)
data=pandapower_batch(n,'timeseries',p)
assert len(data['rows'])==168
for (key,s),r in zip(p.iterrows(),data['rows']):
    assert key==r['source']
    m=fresh();m.load.p_mw*=s.load_p;m.load.q_mvar*=s.load_q
    print(json.dumps(dict(source=int(key),**check(m,r))),flush=True)
changes=[('close62',[('switch',62,True)]),('open61',[('switch',61,False)]),('line31_backup',[('switch',62,True),('line',31,False)])]
for r in equipment_scenarios(n,changes)['rows']+pandapower_batch(n,'n1')['rows']:
    tag=r['source'];edits=dict(changes).get(tag) if isinstance(tag,str) else [(*tag,False)]
    m=fresh()
    for tab,key,value in edits:m[tab].at[key,'closed' if tab=='switch' else 'in_service']=value
    print(json.dumps(dict(source=tag,**check(m,r))),flush=True)
assert n.switch.equals(fresh().switch) and n.trafo3w.in_service.all()
