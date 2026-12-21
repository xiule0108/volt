"""Check the full matrices including structural zeros, with no relative slack."""
import os
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import numpy as np
from reference import read, internal, makeYbus, CASES, BLOBS

VOLT = os.environ.get("VOLT", "bazel-bin/volt_proved")


def check(path):
    ids, base, bus, _, line = internal(read(path))
    index = {i: k for k, i in enumerate(ids)}
    yref = makeYbus(base, bus, line)[0].toarray()
    got = np.zeros_like(yref)
    keys = set()
    for i, j, g, b in json.loads(subprocess.check_output([VOLT, "ybus", path])):
        assert (i, j) not in keys
        keys.add((i, j))
        got[index[i], index[j]] = complex(g, b)
    delta = np.abs(got - yref)
    i, j = np.unravel_index(np.argmax(delta), delta.shape)
    print(json.dumps(dict(case=path.name, n=len(ids), entries=delta.size,
                          nnz=int(np.count_nonzero(got)), max_abs=float(delta[i, j]),
                          worst=[int(ids[i]), int(ids[j])]), allow_nan=False), flush=True)
    return delta.max() < 1e-12


if __name__ == "__main__":
    results = [check(CASES / name) for name in BLOBS]
    shift = CASES.parent / "fixtures/shift.m"
    results.append(check(shift))
    with tempfile.TemporaryDirectory() as folder:
        for path in [shift] + [CASES / name for name in BLOBS]:
            case = read(path)
            for key in ("bus", "gen", "branch"):
                a = case[key]
                case[key] = np.where(np.isfinite(a), a, None).tolist()
            data = Path(folder, "case.json")
            data.write_text(json.dumps(case, allow_nan=False))
            assert subprocess.check_output([VOLT, "ybus", data]) == subprocess.check_output([VOLT, "ybus", path])
        for which in ("bad slack", "bad id", "zero impedance", "bad tap", "duplicate key", "overflow"):
            case = read(shift)
            if which == "bad slack":
                case["bus"][0, 1] = 1
            if which == "bad id":
                case["branch"][0, 0] = 4321
            if which == "zero impedance":
                case["branch"][0, 2:4] = 0
            if which == "bad tap":
                case["branch"][0, 8] = -1
            text = json.dumps(case, default=lambda a: a.tolist())
            if which == "duplicate key":
                text = '{"bus":[],' + text[1:]
            if which == "overflow":
                text = text.replace("50.0", "1e999")
            data.write_text(text)
            r = subprocess.run([VOLT, "ybus", data], capture_output=True)
            assert r.returncode == 2 and "error" in json.loads(r.stderr), which
        print(json.dumps(dict(json_equivalence=len(results), rejected_invalid=6)))
    sys.exit(0 if all(results) else 1)
