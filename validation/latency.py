"""Tail diagnostic for the 179-bus feeder. Keep the default Python GC policy."""
import copy,gc,itertools,json,os,sys,time
from statistics import median
import pandapower.networks as nw
from ledger_cases import native
from feeders import compare_all
from volt_pandapower import pandapower_study
import volt_distribution as current
import rc5_distribution as previous
import volt_feeders
clock=time.perf_counter_ns
traces=[]
def observe(event,info):
    traces.append((event,info['generation'],clock(),info.get('collected',0)))
def main():
    if not __debug__:raise SystemExit('assertions required')
    n=nw.mv_oberrhein()
    native(n)
    original=n.load.scaling.copy()
    bins={'rc5':os.environ['VOLT_RC5'],'rc6':os.environ['VOLT_STUDY']}
    keys=('pp','rc5','rc6')
    orders=list(itertools.permutations(keys))
    gc.callbacks.append(observe)
    print(json.dumps(dict(task='env',threshold=gc.get_threshold(),enabled=gc.isenabled())),flush=True)
    for scenario in ('fresh','reuse'):
        nets={k:copy.deepcopy(n) for k in keys}
        for index in range(-1,180):
            if scenario=='fresh':
                nets={k:copy.deepcopy(n) for k in keys}
            ratio=1.0 if scenario=='fresh' else .96+(index%15)*.005
            order=orders[index%6]
            run={}
            for key in order:
                g=nets[key]
                g.load['scaling']=original*ratio
                sys.modules['volt_distribution']=previous if key=='rc5' else current
                traces.clear()
                cpu=time.thread_time_ns()
                start=clock()
                if key=='pp': native(g)
                else: pandapower_study(g,binary=bins[key])
                elapsed=clock()-start
                cpu=time.thread_time_ns()-cpu
                events=traces.copy()
                events=[(a[1],b[2]-a[2],b[3])for a,b in zip(events,events[1:]) if
                        a[0]=='start' and b[0]=='stop' and a[2]>=start and b[2]<=start+elapsed]
                run[key]=dict(ns=elapsed,cpu=cpu,collections=events)
            sys.modules['volt_distribution']=current
            for key in ('rc5','rc6'):
                g=nets[key]
                for tab in ('bus','line','trafo'):g['res_'+tab]=nets['pp']['res_'+tab]
                d=compare_all(g)
                run[key]['max_deg']=d['deg']
                run[key]['max_vm']=d['vm']
                run[key]['max_ka']=d['all_ka']
                run[key]['max_loading']=d['pct']
            print(json.dumps(dict(task='tail',scenario=scenario,index=index,ratio=ratio,order=order,
                                  result=run),allow_nan=False),flush=True)
    gc.callbacks.remove(observe)
    print(json.dumps(dict(task='complete')),flush=True)
if __name__=='__main__':main()
