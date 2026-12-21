"""Independent CPU numerical check at all buses for two large cases and connected N-1 samples."""
from pathlib import Path
import sys,os,json,subprocess
import numpy as np
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/"tests"))
from check_pf import compare, volt, angles
from reference import Reference, makeYbus
from scipy.sparse.csgraph import connected_components
from scipy.sparse import csr_matrix

for n in [2869,9241]:
    path=root/f"out/qualification/case{n}pegase.m"
    ref=Reference(path)
    compare(path,ref,out=Path(os.environ["BUS_OUTPUT"]))
    m=len(ref.line)
    ids=[1+(m-1)*j//11 for j in range(12)]
    rows=volt("n1",path,"--threads","1","--voltages","--outages",",".join(map(str,ids)))["rows"]
    assert [r["id"] for r in rows]==ids
    for k,row in zip(ids,rows):
        branch=ref.line.copy()
        branch[k-1,10]=0
        live=branch[:,10]>0
        links=branch[live,:2].astype(int)
        graph=csr_matrix((np.ones(len(links)),(links[:,0],links[:,1])),shape=(n,n))
        island=connected_components(graph,directed=False,return_labels=False)>1
        assert island==(row["status"]=="ISLAND")
        if island:
            print(json.dumps(dict(case=n,id=k,status="island")),flush=True)
            continue
        y,f,t=makeYbus(ref.base,ref.bus,branch)
        v,ok,it=ref.solve(ref.initial(),Y=y)
        assert ok and row["converged"]
        a=np.array(row["voltage"])
        assert np.array_equal(ref.ids,a[:,0])
        vm=float(np.max(np.abs(a[:,1]-np.abs(v))))
        deg=float(np.max(angles(a[:,2],np.angle(v,deg=True))))
        back=a[:,1]*np.exp(1j*np.deg2rad(a[:,2]))
        mismatch=back*np.conj(y@back)-ref.target
        balance=float(max(abs(mismatch.real[np.r_[ref.pv,ref.pq]]).max(),abs(mismatch.imag[ref.pq]).max()))
        assert max(vm,deg)<1.e-7 and balance<1.e-8
        print(json.dumps(dict(case=n,id=k,status="ok",vm=vm,deg=deg,balance=balance,pivots=row["repivots"])),flush=True)
