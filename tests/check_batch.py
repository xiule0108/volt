"""Compare threads, disconnection modes, per-bus values and profile protocols."""
import json
import struct
import tempfile
from pathlib import Path

import numpy as np

from check_pf import volt, angles
from reference import CASES, Reference


def outages():
    for case in ("case118","case300","case1354pegase"):
        path = CASES / (case+".m")
        one = volt("n1", path, "--threads", "1")
        four = volt("n1", path, "--threads", "4")
        assert one["symbolic_builds"] == four["symbolic_builds"] == 1
        assert one["rows"] == four["rows"] and four["threads"] == 4
        ref = Reference(path)
        ids = (np.flatnonzero(ref.line[:,10])+1).tolist()
        assert [r["id"] for r in one["rows"]] == ids
        assert one["count"] == one["converged"] + one["failed"] + one["islands"] == len(ids)
        print(json.dumps(dict(case=case, **{k:v for k,v in four.items() if k!="rows"})), flush=True)
    path = CASES.parent/"fixtures/shift.m"
    both = volt("n1",path,"--threads","2","--voltages")
    assert [x["id"] for x in both["rows"]] == [1,2]
    assert both["converged"] == 2 and both["islands"] == 0
    sub = volt("n1",path,"--outages","2,1","--voltages")
    assert sub["rows"] == both["rows"][::-1]
    for selected in ("0","3","1,1","4","1.1"):
        assert "error" in volt("n1",path,"--outages",selected,code=2)
    print(json.dumps(dict(parallel_outages=2, offline_excluded=1, invalid_sets=5)))


def series(folder):
    path = CASES/"case118.m"
    csv = folder/"scale.csv"
    js = folder/"scale.json"
    binary = folder/"scale.bin"
    rows = [[1,1,1],[1,1,1],[0.98,0.97,0.98],[0.99,1.01,0.995],[1.02,1,1]]
    csv.write_text("load_p,load_q,source_p\n"+"\n".join(",".join(map(str,r)) for r in rows))
    js.write_text(json.dumps(rows))
    binary.write_bytes(b"".join(struct.pack("<ddd",*r) for r in rows))

    def run(profiles, threads="1", code=0):
        return volt("timeseries",path,"--profiles",profiles,"--threads",threads,"--voltages",code=code)

    one = run(csv)
    assert one == run(js) == run(binary)
    assert one["symbolic_builds"] == 1 and one["warm_starts"] == 4
    assert one["rows"][1]["iterations"] == 0
    two = run(csv,"2")
    assert two["threads"] == 2 and two["warm_starts"] == 3
    ref = Reference(path)
    v = ref.initial()
    for r, a, b in zip(rows, one["rows"], two["rows"], strict=True):
        target = ref.generation.real*r[2]-ref.demand.real*r[0]+1j*(ref.generation.imag-ref.demand.imag*r[1])
        v, ok, _ = ref.solve(v, target)
        assert ok
        for candidate in (a,b):
            values = np.array(candidate["voltage"])
            assert np.all(values[:,0] == ref.ids)
            assert abs(abs(v)-values[:,1]).max() < 1e-7
            assert angles(np.angle(v,deg=True),values[:,2]).max() < 1e-7
    binary.write_bytes(b"x")
    assert run(binary, code=2)["error"] == "TRUNCATED_PROFILE"
    binary.write_bytes(struct.pack("<ddd",1,1,float("nan")))
    assert run(binary, code=2)["error"] == "NONFINITE_PROFILE"
    js.write_text("[]")
    assert run(js, code=2)["error"] == "EMPTY_PROFILE"
    js.write_text(json.dumps([[1,1,1,1]]))
    assert run(js)["rows"][0] == one["rows"][0]
    print(json.dumps(dict(formats=3, series_steps=len(rows), per_bus_checks=2*len(rows)*len(ref.ids),
                          invalid_profiles=3, symbolic_builds=1)))
    annual = volt("timeseries",path,"--profiles","out/year.csv","--threads","1")
    assert annual["symbolic_builds"] == 1 and annual["warm_starts"] == 8759
    assert annual["count"] == annual["converged"] == 8760
    assert [r["id"] for r in annual["rows"]] == list(range(1,8761))
    print(json.dumps({k:v for k,v in annual.items() if k!="rows"}))


if __name__ == "__main__":
    outages()
    with tempfile.TemporaryDirectory() as folder:
        series(Path(folder))
