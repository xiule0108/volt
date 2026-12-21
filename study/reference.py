"""Read original device rows directly into pandapower. Never import volt's converted network."""
import numpy as np
import pandapower as pp
from pandapower.shortcircuit import calc_sc


def equipment(d):
    net = pp.create_empty_network(f_hz=d["frequencyHz"],sn_mva=d["baseMVA"])
    kv={}
    for i,v,lo,hi,_ in d["nodes"]:
        pp.create_bus(net, v, index=i,min_vm_pu=lo,max_vm_pu=hi)
        kv[i]=v
    for _,i,r,p,_,vm,pmin,pmax,qmin,qmax,*_ in d["generators"]:
        if r:
            _,s,rx=next(a for a in d["sources"] if a[0]==i)
            pp.create_ext_grid(net,i,vm_pu=vm,s_sc_max_mva=s,rx_max=rx)
        else:
            pp.create_gen(net,i,p,vm_pu=vm,min_p_mw=pmin,max_p_mw=pmax,min_q_mvar=qmin,max_q_mvar=qmax)
    for _,i,p,q in d["loads"]:
        pp.create_load(net,i,p,q)
    for _,i,p,q in d.get("shunts", []):
        pp.create_shunt(net,i,-q,p_mw=p)
    for i,f,t,km,r,x,c,ka,n,on in d["lines"]:
        pp.create_line_from_parameters(net,f,t,km,r,x,c,ka,parallel=n,in_service=bool(on),index=i)
    def tap(ratio):
        if ratio == 1:
            return {}
        return dict(tap_pos=1,tap_neutral=0,tap_step_percent=100*(ratio-1),
                    tap_changer_type="Ratio",tap_side="hv",tap_min=0,tap_max=1)
    for i,h,l,s,vk,vkr,ratio,deg,kw,i0,on in d["trafo"]:
        pp.create_transformer_from_parameters(net,h,l,s,kv[h],kv[l],vkr,vk,kw,i0,deg,
                                              in_service=bool(on),index=i,**tap(ratio))
    for i,h,m,l,sh,sm,sl,zh,zm,zl,rh,rm,rl,ratio,dm,dl,kw,i0,on in d["trafo3w"]:
        pp.create_transformer3w_from_parameters(net,h,m,l,kv[h],kv[m],kv[l],sh,sm,sl,zh,zm,zl,rh,rm,rl,
                                                kw,i0,dm,dl,in_service=bool(on),index=i,**tap(ratio))
    for i,f,kind,t,state in d["switches"]:
        pp.create_switch(net,f,t,["b","l","t","t3"][kind],closed=bool(state),index=i)
    return net


def run(net):
    pp.runpp(net,init="flat",calculate_voltage_angles=True,trafo_model="pi",trafo_loading="power",
             numba=False,tolerance_mva=1e-10,voltage_depend_loads=False)
    return net.res_bus[["vm_pu","va_degree"]].to_numpy(), net.res_line[["i_from_ka","i_to_ka"]].to_numpy()


def short(net):
    calc_sc(net,case="max",fault="3ph",lv_tol_percent=10)
    return net.res_bus_sc.ikss_ka.to_numpy()


if __name__=="__main__":
    import json
    from pathlib import Path
    d=json.loads((Path(__file__).parent/"examples/substation.json").read_text())
    net=equipment(d)
    print(run(net))
    print(short(net))


def literal(path):
    """Parse literal numeric tables, with no MATLAB evaluation."""
    import re
    text = re.sub(r"%[^\n]*", "", path.read_text())
    def table(name):
        values = re.search(r"mpc\." + name + r"\s*=\s*\[(.*?)\]", text, re.S)[1]
        return [[float(x) for x in row.replace(","," ").split()]
                for row in re.split(r";|\n", values) if row.strip()]
    base = float(re.search(r"mpc\.baseMVA\s*=\s*([^;]+);",text)[1])
    return dict(version="2",baseMVA=base,**{name:table(name) for name in ("bus","gen","branch","gencost")})


def internal(d):
    from pandapower.pypower.idx_brch import branch_cols
    bus,gen,br,cost=(np.array(d[k],float) for k in ("bus","gen","branch","gencost"))
    ids={i:k for k,i in enumerate(bus[:,0])}
    live=gen[:,7]>0
    gen=gen[live]
    br=br[br[:,10]==1]
    for a,k in [(bus,0),(gen,0),(br,0),(br,1)]:
        a[:,k]=[ids[i] for i in a[:,k]]
    br=np.pad(br,((0,0),(0,branch_cols-br.shape[1])))
    return dict(version="2",baseMVA=d["baseMVA"],bus=bus,gen=gen,branch=br,gencost=cost[live])


def dispatch(ppc,ac):
    # scipy >=1.14 removed the .H spelling still used by the AC OPF Hessian.
    # Restore the alias only inside the test process. No solver edits.
    from scipy.sparse import spmatrix
    if not hasattr(spmatrix, "H"):
        spmatrix.H=property(lambda a: a.getH())
    from pandapower.pypower.opf import opf
    from pandapower.pypower.ppoption import ppoption
    # For zero rated branches use the upstream path with a defined empty
    # Hessian. Both representations then add exactly zero flow constraints.
    flow=0 if np.any(ppc['branch'][:,5]>0) else 2
    options=ppoption(PF_DC=not ac,OPF_FLOW_LIM=flow,VERBOSE=0,OUT_ALL=0,INIT="flat",
                    OPF_VIOLATION=1e-8,PDIPM_FEASTOL=1e-8,PDIPM_GRADTOL=1e-8,
                    PDIPM_COMPTOL=1e-8,PDIPM_COSTTOL=1e-8,PDIPM_MAX_IT=150)
    return opf(ppc,options)
