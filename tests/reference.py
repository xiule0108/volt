"""Independent MATPOWER literal reader and pandapower adapter. Run in volt-dev."""
from pathlib import Path
import hashlib
import json
import re

import numpy as np
from pandapower.pypower.idx_brch import branch_cols
from pandapower.pypower.makeYbus import makeYbus

CASES = Path(__file__).resolve().parent / "cases"
BLOBS = json.loads((CASES / "git-blobs.json").read_text())


def blob(path):
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def read(path, verify_hash=True):
    path = Path(path)
    if verify_hash and path.name in BLOBS:
        assert blob(path) == BLOBS[path.name], path
    text = re.sub(r"%[^\n]*", "", path.read_text())

    def table(name):
        values = re.search(r"mpc\." + name + r"\s*=\s*\[(.*?)\]", text, re.S)[1]
        return np.array([[float(x) for x in row.replace(",", " ").split()]
                         for row in re.split(r";|\n", values) if row.strip()])

    base = float(re.search(r"mpc\.baseMVA\s*=\s*([^;]+);", text)[1])
    return dict(baseMVA=base, bus=table("bus"), gen=table("gen"), branch=table("branch"))


def internal(case):
    bus = case["bus"].copy()
    gen = case["gen"].copy()
    line = case["branch"].copy()
    ids = bus[:, 0].astype(int)
    index = {i: k for k, i in enumerate(ids)}
    assert len(index) == len(ids)
    bus[:, 0] = np.arange(len(ids))
    gen[:, 0] = [index[i] for i in gen[:, 0]]
    for k in [0, 1]:
        line[:, k] = [index[i] for i in line[:, k]]
    # MATPOWER v2 lacks the asymmetric impedances and conductances in pp.
    line = np.pad(line, ((0, 0), (0, branch_cols-line.shape[1])))
    return ids, case["baseMVA"], bus, gen, line


class Reference:
    """Run the native Newton routine on its original ppci/π representation."""

    def __init__(self, path, tol=1e-8, max_it=30, numba=True, verify_hash=True):
        from pandapower.pypower.makeSbus import makeSbus
        self.ids, self.base, bus, gen, self.line = internal(read(path, verify_hash))
        self.bus = np.pad(bus, ((0,0), (0, 64-bus.shape[1])))
        self.gen = gen
        self.Y, self.Yf, self.Yt = makeYbus(self.base, self.bus, self.line)
        self.target = makeSbus(self.base, self.bus, gen)
        self.demand = (bus[:, 2] + 1j*bus[:, 3]) / self.base
        self.generation = self.target + self.demand
        self.vg = bus[:, 7].copy()
        self.qmax = np.zeros(len(bus))
        self.qmin = np.zeros(len(bus))
        self.ports = np.zeros(len(bus), dtype=int)
        for row in gen[gen[:, 7] > 0]:
            i = int(row[0])
            self.vg[i] = row[5]
            self.qmax[i] += row[3] / self.base
            self.qmin[i] += row[4] / self.base
            self.ports[i] += 1
        self.ref = np.flatnonzero(bus[:, 1] == 3)
        self.pv = np.flatnonzero((bus[:, 1] == 2) & (self.ports > 0))
        self.pq = np.setdiff1d(np.arange(len(bus)), np.r_[self.ref, self.pv])
        self.ppci = {key:np.zeros((0, 64)) for key in (
            'svc','tcsc','ssc','vsc','bus_dc','branch_dc','source_dc')}
        self.ppci.update(internal={}, baseMVA=self.base, bus=self.bus, gen=gen, branch=self.line)
        self.options = dict(tolerance_mva=tol, max_iteration=max_it, numba=numba,
                            algorithm="nr", voltage_depend_loads=False, distributed_slack=False,
                            v_debug=False, use_umfpack=False, permc_spec=None)

    def initial(self, given=False):
        angle = np.deg2rad(self.bus[:, 8]) if given else np.zeros(len(self.bus))
        vm = self.bus[:, 7].copy() if given else np.ones(len(self.bus))
        angle[self.ref] = np.deg2rad(self.bus[self.ref, 8])
        vm[self.ref] = self.vg[self.ref]
        vm[self.pv] = self.vg[self.pv]
        return vm * np.exp(1j*angle)

    def solve(self, v0, target=None, Y=None, pv=None, pq=None):
        from pandapower.pypower.newtonpf import newtonpf
        return newtonpf(self.Y if Y is None else Y, self.target if target is None else target,
                        v0.copy(), self.ref, self.pv if pv is None else pv,
                        self.pq if pq is None else pq, self.ppci, self.options,
                        makeYbus=makeYbus)[:3]


if __name__ == "__main__":
    for name in BLOBS:
        ref = Reference(CASES/name)
        for given in (False, True):
            v, ok, step = ref.solve(ref.initial(given))
            print(name, 'given' if given else 'flat', bool(ok), step,
                  float(np.min(np.abs(v))), flush=True)
