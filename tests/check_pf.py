"""Acceptance at every original bus. No reference values are embedded in volt."""
import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from reference import CASES, BLOBS, Reference

VOLT = os.environ.get("VOLT", "bazel-bin/volt_proved")


def volt(*args, code=0):
    proc = subprocess.run([VOLT, *args], capture_output=True, text=True)
    assert proc.returncode == code, (args, proc.returncode, proc.stdout[:460], proc.stderr[:460])
    return json.loads(proc.stderr if code == 2 else proc.stdout)


def angles(a, b):
    return abs((a - b + 180) % 360 - 180)


def compare(path, ref, given=False, limits=False, out=None):
    flags = ["--init", "case" if given else "flat", "--tol", "1e-8", "--json"]
    if limits:
        flags.append("--q-limits")
    result = volt("solve", path, *flags)
    v = ref.initial(given)
    pv, pq, target = ref.pv.copy(), ref.pq.copy(), ref.target.copy()
    switched = []
    steps = 0
    while True:
        v, success, n = ref.solve(v, target, pv=pv, pq=pq)
        assert success, (path, given, limits, n)
        steps += n
        q = (v * np.conj(ref.Y @ v) + ref.demand).imag
        hit = pv[(q[pv] > ref.qmax[pv]+1e-8) | (q[pv] < ref.qmin[pv]-1e-8)]
        if not limits or not len(hit):
            break
        switched.extend(ref.ids[hit].tolist())
        target.imag[hit] = np.clip(q[hit], ref.qmin[hit], ref.qmax[hit])-ref.demand.imag[hit]
        pq = np.union1d(pq, hit)
        pv = np.setdiff1d(pv, hit)
    rows = np.array(result["voltage"])
    assert np.array_equal(rows[:, 0], ref.ids)
    assert len(rows) == len(ref.ids) and len(set(ref.ids)) == len(rows)
    dm = np.abs(rows[:,1] - np.abs(v))
    da = angles(rows[:,2], np.angle(v, deg=True))
    got = rows[:,1]*np.exp(1j*np.deg2rad(rows[:,2]))
    diff = got * np.conj(ref.Y @ got) - target
    independent = float(max(abs(diff.real[np.r_[pv,pq]]).max(), abs(diff.imag[pq]).max()))
    ref_err = v * np.conj(ref.Y @ v) - target
    norm = float(max(abs(ref_err.real[np.r_[pv,pq]]).max(), abs(ref_err.imag[pq]).max()))
    assert np.all(np.isfinite(rows))
    assert dm.max() < 1e-7 and da.max() < 1e-7, (path, dm.max(), da.max())
    assert max(independent, norm, result["max_mismatch_pu"]) < 1e-8
    assert result["converged"] and result["iterations"] == steps
    assert sorted(switched) == sorted(result["limited"]), (path, switched, result["limited"])
    assert result["switched"] == len(switched)
    assert result["active"] == int((ref.line[:,10] == 1).sum())
    assert result["rated"] == int(((ref.line[:,10] == 1) & (ref.line[:,5] > 0)).sum())
    if result["rated"]:
        sf = got[ref.line[:, 0].astype(int)] * np.conj(ref.Yf @ got)
        st = got[ref.line[:, 1].astype(int)] * np.conj(ref.Yt @ got)
        peak = np.maximum(np.abs(sf), np.abs(st)) * ref.base
        rate = ref.line[:,5]
        ratio = np.divide(peak, rate, out=np.zeros(len(rate)), where=rate>0)
        assert abs(ratio.max() - result["max_loading"]) < 1e-9
        assert abs(ratio[result["worst_branch"]-1] - ratio.max()) < 1e-9
        hot = [x["id"] for x in result["violations"] if x["code"] == "THERMAL_MVA"]
        assert hot == (np.flatnonzero(ratio>1)+1).tolist()
    else:
        assert result["max_loading"] is None and result["worst_branch"] is None
    assert result["safe"] == (result["rated"] == result["active"] and not result["violations"])
    with tempfile.TemporaryDirectory() as folder:
        sol = Path(folder, "sol.json")
        sol.write_text(json.dumps(result, allow_nan=False))
        checked = volt("verify", path, "--solution", sol, *flags[2:])
        assert checked["status"] == result["status"]
        sol.write_text(json.dumps({"voltage": np.c_[ref.ids, abs(v), np.angle(v, deg=True)].tolist()}))
        checked = volt("verify", path, "--solution", sol, *flags[2:])
        assert checked["converged"]
    if out and not given and not limits:
        out.mkdir(exist_ok=True, parents=True)
        np.savetxt(out/(path.stem+".csv"), np.c_[ref.ids,rows[:,1:],np.abs(v),np.angle(v,deg=True),dm,da],
                   delimiter=",", header="bus,volt_vm,volt_va_deg,pp_vm,pp_va_deg,abs_vm,abs_va_deg",
                   comments="",fmt=["%d"]+["%.17g"]*6)
    print(json.dumps(dict(case=path.stem, init=flags[1], q_limits=limits, n=len(v), steps=steps,
                          switched=switched, max_vm=float(dm.max()), max_va_deg=float(da.max()),
                          worst_vm_id=int(ref.ids[dm.argmax()]), worst_va_id=int(ref.ids[da.argmax()]),
                          cert_pu=result["max_mismatch_pu"], pp_pu=norm, recomputed_pu=independent,
                          status=result["status"], violations=len(result["violations"]),
                          rated=result["rated"], active=result["active"])), flush=True)


if __name__ == "__main__":
    out = Path(os.environ.get("BUS_OUTPUT", "out/per_bus"))
    for given, limits in [(False,False),(True,False),(False,True)]:
        for name in BLOBS:
            compare(CASES/name, Reference(CASES/name), given, limits, out)
    path = CASES.parent / "fixtures/shift.m"
    compare(path, Reference(path))
