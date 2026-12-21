"""Adapter for MATPOWER numeric tables held in Python."""
import copy
import math
from volt_common import invoke


def matpower(mpc,operation="opf",**options):
    """Return an independent result alongside the original external-numbered tables."""
    import numpy as np
    d={"version":"2","baseMVA":float(mpc["baseMVA"])}
    for k in ("bus","gen","branch","gencost"):
        if k in mpc:
            a=np.atleast_2d(np.array(mpc[k],float))
            d[k]=a.tolist()
    if str(mpc.get("version","2"))!="2":
        raise ValueError("MATPOWER version")
    for row in d["gen"]:
        for k,default in ((3,math.inf),(4,-math.inf)):
            if row[k]==default:
                row[k]=None
    result=invoke(d,operation,**options)
    output=copy.deepcopy(mpc)
    output["volt"]=result
    if result.get("converged") is not True:
        return output
    buses={int(b[0]):i for i,b in enumerate(d["bus"])}
    # Extra result columns are kept in a separate mapping to avoid giving
    # stale reference outputs or the original operating point new meanings.
    output["volt_bus"]={i:{} for i in buses}
    for bus,vm,va in result.get("voltage",[]):
        output["volt_bus"][bus].update(vm_pu=vm,va_degree=va)
    for bus,price in result.get("prices_per_mwh",[]):
        output["volt_bus"][bus]["lam_p"]=price
    return output
