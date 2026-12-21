import json,sys,time,traceback
import pandapower.networks as nw
from ledger_cases import native,compare,CASES,run
from volt_pandapower import pandapower_study
for tag in CASES:
    try:
        print(json.dumps(dict(task='coverage',**run(tag))),flush=True)
        g=getattr(nw,tag)()
        def new():return pandapower_study(g,equivalent=tag in ('case118','case300','case9241pegase'))
        def ref():return native(g)
        for i in range(-1,5):
            times={}
            for fn in ([new,ref] if i%2 else [ref,new]):
                start=time.perf_counter_ns();fn();times[fn.__name__]=time.perf_counter_ns()-start
            print(json.dumps(dict(task='first' if i<0 else 'pair',index=i,name=tag,first='volt' if i%2 else 'pandapower',
                                  original_ns=times['ref'],volt_ns=times['new'],**compare(g))),flush=True)
    except Exception as e:traceback.print_exc();print(json.dumps(dict(task='failure',name=tag,detail=str(e)[:250])))
