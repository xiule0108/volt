"""Run one process per grid/method so peak RSS has a fresh high-water mark."""
import csv,json,resource,sys,subprocess,time,os,gzip
from pathlib import Path
import numpy as np
import pandapower as pp
from pandapower.shortcircuit import calc_sc
from volt_pandapower import pandapower_study
def case(n):
    net=pp.create_empty_network(sn_mva=100.,f_hz=50.)
    i=np.arange(n)
    pp.create_buses(net,n,110.,min_vm_pu=.9,max_vm_pu=1.1)
    pp.create_ext_grid(net,0,s_sc_max_mva=4000.,rx_max=.1)
    j=i[1:]
    pp.create_lines_from_parameters(net,(j-1)//2,j,5.+(j%7)*.2,.08,.4,0.,1.)
    return net
folder=Path('evidence/fault');folder.mkdir(exist_ok=True)
def worker(n,method):
    g=case(n)
    t=time.perf_counter()
    residual=None
    if method=='volt':
        r=pandapower_study(g,'fault')
        values=g.res_volt_bus.ikss_ka.loc[g.bus.index].values
        residual=float(r['inverse_error'])
    else:
        calc_sc(g,fault='3ph',case='max',lv_tol_percent=10,inverse_y=(method=='inverse'))
        values=g.res_bus_sc.ikss_ka.loc[g.bus.index].values
    elapsed=time.perf_counter()-t
    assert len(values)==n and np.isfinite(values).all() and min(values)>0
    print(json.dumps(dict(n=n,method=method,seconds=elapsed,pp=pp.__version__,max_residual=residual,
        python_peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        child_peak_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,ka=values.tolist())))
def check(n):
    rows=[]
    for m in ['volt','factor','inverse']:
        p=subprocess.run([sys.executable,'-B',__file__,str(n),m],capture_output=True,text=True,timeout=500)
        if p.returncode: raise ArithmeticError((m,p.stderr[-590:]))
        rows.append(json.loads(p.stdout.splitlines()[-1]))
    a=np.array([r.pop('ka') for r in rows]).T
    with gzip.open(folder/f'{n}.csv.gz','wt') as stream:
        out=csv.writer(stream);out.writerow(['bus','volt_ka','factor_ka','inverse_ka'])
        for k,val in enumerate(a):out.writerow([k,*val])
    errors=abs(a[:,0,None]-a[:,1:]).max(axis=0)
    print(json.dumps(dict(nodes=n,methods=rows,delta_ka=errors.tolist(),worst_bus=abs(a[:,0,None]-a[:,1:]).max(axis=1).argmax().item(),
          passed=bool(errors.max()<1e-7 and rows[0]['max_residual']<1e-8))),flush=True)
if len(sys.argv)==3:worker(int(sys.argv[1]),sys.argv[2])
else:
    for n in (32,2047,2048,2049,4096):
        try:check(n)
        except Exception as e: print(json.dumps(dict(nodes=n,passed=False,error=str(e))),flush=True)
