"""Independent end-to-end checks and optional x86 timing. Outputs one JSON object per line."""
import argparse
import copy
import hashlib
import json
import os
import platform
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
import warnings
import numpy as np
from reference import equipment, run, short, internal, literal, dispatch, pp

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
CASES=ROOT/"tests/cases"
VOLT=Path(os.environ.get("VOLT_STUDY",ROOT/"out/study/volt")).resolve()
SUB=HERE/"examples/substation.json"
MARKET=HERE/"examples/market.json"
BLOBS=json.loads((CASES/"git-blobs.json").read_text())
warnings.filterwarnings("ignore",category=FutureWarning,module="pandapower.build_branch")


def emit(**data):
    print(json.dumps(data,sort_keys=True,allow_nan=False),flush=True)


def call(cmd,path,*options,code=0):
    if isinstance(path,dict):
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder,"case.json")
            file.write_text(json.dumps(path,allow_nan=False))
            return call(cmd,file,*options,code=code)
    p=subprocess.run([VOLT,cmd,path,*options],capture_output=True,timeout=180)
    assert p.returncode==code, (cmd,str(path),p.returncode,p.stdout[:220],p.stderr[:240])
    return json.loads(p.stderr if code==2 else p.stdout)


def err(a,b):
    a,b=np.asarray(a),np.asarray(b)
    assert a.shape==b.shape and np.isfinite(a).all() and np.isfinite(b).all()
    return float(np.max(np.abs(a-b)))


def devices():
    origin=json.loads(SUB.read_text())
    for cmd in ("compile","inspect","fault","dcopf","opf"):
        opts=("--ledger",) if cmd in ("dcopf","opf") else ()
        assert call(cmd,SUB,*opts)==call(cmd,SUB.with_suffix(".csv"),*opts)
    for case in ("open","closed","tap_and_loss","parallel","shift","overload","missing","shunt"):
        d=copy.deepcopy(origin)
        if case=="closed": d["switches"][1][4]=1
        if case=="tap_and_loss":
            d["trafo"][0][6:10]=[1.0125,0,10,0.32]
            d["trafo3w"][0][13:18]=[1.025,0,0,35,0.3]
        if case=="parallel": d["lines"][0][8]=2
        if case=="shift": d["trafo3w"][0][14:16]=[12,-7]
        if case=="overload":
            d["nodes"][0][4]=16
            d["lines"][0][7]=0.08
        if case=="missing": d["nodes"][0][4]=d["lines"][0][7]=0
        if case=="shunt": d["shunts"]=[[8,201,0.05,1.25]]
        net=equipment(d)
        v,i=run(net)
        model=call("compile",d)
        got=call("inspect",d)
        plain=call("solve",model,"--tol","1e-10")
        assert plain["converged"]
        sc=call("fault",d)
        expected_sc=short(equipment(d))
        results=np.array([[b["vm_pu"],b["va_deg"]] for b in got["buses"]])
        current=np.array([[e["from_ka"],e["to_ka"]] for e in got["equipment"] if e["kind"]==1])
        loads=np.array([e["loading_percent"] for e in got["equipment"] if e["kind"]==2])
        delta=dict(vm=err(results[:,0],v[:,0]),va_deg=err(results[:,1],v[:,1]),
                   current_ka=err(current,i),ikss_ka=err([a["ikss_ka"] for a in sc["buses"]],expected_sc),
                   trafo_pct=err(loads,net.res_trafo.loading_percent.values),
                   trafo3w_pct=err([max(e["loading_percent"] for e in got["equipment"] if e["kind"]==3)],net.res_trafo3w.loading_percent.values))
        emit(task="equipment",case=case,errors=delta,limits_pass=got["limits_pass"],
             covered=sc["covered"],exceeded=sc["exceeded"],n_bus=len(v),n_equipment=len(got["equipment"]))
        assert max(delta.values())<1e-6 and max(delta["vm"],delta["va_deg"])<1e-7,(case,delta)
        assert got["limits_pass"]==(case not in ("overload","missing"))
        assert sc["all_within_limits"]==(case not in ("overload","missing"))
        assert sc["exceeded"]==(case=="overload") and sc["covered"]==6-int(case=="missing")
        if case=="open": assert 0.002<current[1,0]<0.004 and current[1,1]<1e-10
        if case=="closed": assert current[1,1]>0.01
    for code in ("MISSING_SOURCE_IMPEDANCE","SWITCH_TERMINAL","DUPLICATE_EQUIPMENT_ID",
                 "ACTIVE_COST_ROWS_REQUIRED","TRANSFORMER_Z","INVALID_BUS_TIE","SWITCH_OR_SERVICE_STATE"):
        d=copy.deepcopy(origin)
        if code=="MISSING_SOURCE_IMPEDANCE": d.pop("sources")
        if code=="SWITCH_TERMINAL": d["switches"][1][3]=888
        if code=="DUPLICATE_EQUIPMENT_ID": d["lines"][0][0]=32
        if code=="ACTIVE_COST_ROWS_REQUIRED":
            d["generators"][0]=d["generators"][0][:10]
            assert call("inspect",d)["limits_pass"]
            assert call("opf",d,"--ledger",code=2)["error"]==code
            continue
        if code=="TRANSFORMER_Z": d["trafo3w"][0][10]=100
        if code=="INVALID_BUS_TIE": d["switches"][0][3]=301
        if code=="SWITCH_OR_SERVICE_STATE": d["switches"][1][-1]=2
        assert call("fault",d,code=2)["error"]==code
    d=copy.deepcopy(origin)
    d["switches"][0][4]=0
    assert call("inspect",d,code=1)["status"]=="ISLAND"
    d=copy.deepcopy(origin)
    d["lines"][1][-1]=0
    assert call("inspect",d)["out_of_service"]==[[1,32]]
    emit(task="device_guards",invalid=7,islands=1,offline=1,format_pairs=5)


def pricing():
    d=json.loads(MARKET.read_text())
    for cmd in ("dcopf","opf"):
        for constrained in (True,False):
            case=copy.deepcopy(d)
            if not constrained: case["lines"][0][7]*=2
            v=call(cmd,case,"--ledger")
            prices=np.array(v["prices_per_mwh"])[:,1]
            fd=[]
            for i in (101,202):
                costs=[]
                for h in (-0.01,0.01):
                    modified=copy.deepcopy(case)
                    modified["loads"].append([32,i,h,0.0])
                    costs.append(call(cmd,modified,"--ledger")["cost_per_hour"])
                fd.append((costs[1]-costs[0])/0.02)
            assert err(prices,fd)<0.001,(prices,fd)
            if cmd=="dcopf":
                assert err(prices,[200,500 if constrained else 200])<1e-5
                assert abs(v["cost_per_hour"]-(18000 if constrained else 12000))<1e-4
            emit(task="price_sensitivity",model=cmd,congested=constrained,prices=prices.tolist(),
                 finite_difference=fd,cost=v["cost_per_hour"],dispatch=[r["mw"] for r in v["generators"]])
    d["loads"][0][2]=210
    assert call("dcopf",d,"--ledger",code=1)["status"]=="INSUFFICIENT_CAPACITY"
    d["generators"][0][10]=-0.02
    assert call("opf",d,"--ledger",code=2)["error"]=="NONCONVEX_GENERATOR_COST"


def check_case(name,ac):
    path=CASES/name
    data=path.read_bytes()
    assert hashlib.sha1(b"blob %d\0"%len(data)+data).hexdigest()==BLOBS[name]
    case=literal(path)
    ppc=internal(case)
    answer=dispatch(internal(case),ac)
    assert answer["success"], (name,ac,"reference")
    cmd="opf" if ac else "dcopf"
    v=call(cmd,path)
    assert v["primal_pu"]<1e-10 and v["stationarity_scaled"]<1e-10 and v["complementarity_scaled"]<1e-10
    assert v["balance_check_pu"]<1e-8 and v["converged"]
    gen=ppc["gen"]
    pg=np.array([a["mw"] for a in v["generators"]])
    price=np.array(v["prices_per_mwh"])
    assert price[:,0].tolist()==[b[0] for b in case["bus"]]
    assert [a["id"] for a in v["generators"]]==[i+1 for i,g in enumerate(case["gen"]) if g[7]>0]
    assert (pg<=gen[:,8]+1e-6).all() and (pg>=gen[:,9]-1e-6).all()
    cost=sum(np.polyval(row[4:],p) for row,p in zip(ppc["gencost"],pg,strict=True))
    assert abs(cost-v["cost_per_hour"])<1e-7
    branch=ppc["branch"]
    rates=branch[:,5]
    valid=rates>0
    assert v["active"]==len(rates) and v["rated"]==int(valid.sum())
    assert [k["branch"] for k in v["branches"]]==[i+1 for i,k in enumerate(case["branch"]) if k[10]>0]
    rows=np.array([[a["from_mw"],a["to_mw"]] for a in v["branches"]])
    pbus=ppc["bus"]
    injection=np.zeros(len(pbus),complex)
    injection.real=-pbus[:,2]
    np.add.at(injection,gen[:,0].astype(int),pg)
    if ac:
        from pandapower.pypower.makeYbus import makeYbus
        qg=np.array([a["mvar"] for a in v["generators"]])
        assert (qg<=gen[:,3]+1e-6).all() and (qg>=gen[:,4]-1e-6).all()
        vm=np.array(v["voltage"])[:,1]
        assert (vm<=pbus[:,11]+1e-7).all() and (vm>=pbus[:,12]-1e-7).all()
        volts=vm*np.exp(1j*np.deg2rad(np.array(v["voltage"])[:,2]))
        Y,Yf,Yt=makeYbus(ppc["baseMVA"],pbus,branch)
        injection.imag=-pbus[:,3]
        np.add.at(injection,gen[:,0].astype(int),1j*qg)
        residual=err(injection/ppc["baseMVA"],volts*np.conj(Y@volts))
        flow=np.array([volts[branch[:,i].astype(int)]*np.conj(M@volts)*ppc["baseMVA"] for i,M in enumerate((Yf,Yt))]).T
        assert err(flow,rows+1j*np.array([[a["from_mvar"],a["to_mvar"]] for a in v["branches"]]))<1e-6
    else:
        injection.real-=pbus[:,4]
        flow=rows
        for i in (0,1): np.add.at(injection,branch[:,i].astype(int),-rows[:,i])
        residual=float(np.max(np.abs(injection)))/ppc["baseMVA"]
    assert (abs(flow[valid])<=rates[valid,None]+1e-5).all() and residual<1e-8,(name,residual)
    diff=dict(cost=abs(float(answer["f"])-v["cost_per_hour"]),price=err(price[:,1],answer["bus"][:,13]),
              pg=err(pg,answer["gen"][:,1]))
    emit(task=cmd,case=name,cost=v["cost_per_hour"],reference_cost=float(answer["f"]),delta=diff,
         buses=len(price),generators=len(gen),rated=v["rated"],active=v["active"],iterations=v["iterations"],
         checked_balance_pu=residual,unique_dispatch_test=not name.startswith("case1354"))
    assert diff["cost"]<1e-3 and diff["price"]<1e-3 and (name.startswith("case1354") or diff["pg"]<0.01)
    return v


if __name__=="__main__":
    if not __debug__: raise RuntimeError("assertions required")
    parser=argparse.ArgumentParser()
    parser.add_argument("--only",choices=["equipment","pricing","dispatch"])
    args=parser.parse_args()
    emit(task="environment",arch=platform.machine(),pp=pp.__version__,sha256=hashlib.sha256(VOLT.read_bytes()).hexdigest())
    if args.only in (None,"equipment"): devices()
    if args.only in (None,"pricing"): pricing()
    if args.only in (None,"dispatch"):
        for case in BLOBS:
            for ac in (False,True): check_case(case,ac)
    emit(task="complete",scope=args.only or "all")
