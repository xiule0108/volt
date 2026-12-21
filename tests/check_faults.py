"""Closed-form circuits and adversarial external solutions."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile

from check_pf import volt
from reference import CASES

# Two-bus resistive grid. With unity slack, x=0, P_load=0.09 p.u.,
# the exact roots of Vm*(1-Vm)=0.09 are 0.9 and 0.1.
SIMPLE = {
    "baseMVA": 100,
    "bus": [[7,3,0,0,0,0,1,1,0,100,1,1.1,0.8],
            [200,1,9,0,0,0,1,1,0,100,1,1.1,0.8]],
    "gen": [[7,10,0,90,-90,1,100,1,100,0]],
    "branch": [[7,200,1,0,0,20,0,0,0,0,1,-360,360]]
}


def checked(name, d):
    print(json.dumps(dict(test=name, status=d["status"], bus=d.get("bus"),
                          issues=[(v["code"], v["id"]) for v in d.get("violations", [])],
                          repivots=d.get("repivots"))), flush=True)


def test(folder):
    grid = folder/"grid.json"
    sol = folder/"solution.json"

    def write(case):
        grid.write_text(json.dumps(case))

    def verify(v, code=0):
        sol.write_text(json.dumps({"voltage": v, "safe": True, "status": "VERIFIED_SAFE"}))
        return volt("verify", grid, "--solution", sol, code=code)

    write(SIMPLE)
    high = volt("solve", grid)
    assert high["repivots"] > 0 and high["safe"] and abs(high["min_vm"]-0.9) < 1e-8
    checked("zero_diagonal_pivot", high)
    warm = volt("solve", grid, "--solution", save(sol, high))
    assert warm["iterations"] == 0 and warm["safe"]
    checked("warm_start", warm)
    low = verify([[200,0.1,0],[7,1,0]])
    assert not low["safe"] and low["converged"]
    assert {(x["code"], x["id"]) for x in low["violations"]} == {("THERMAL_MVA",1),("LOW_VOLTAGE",200)}
    checked("low_root", low)
    bad = verify([[7,1,0],[200,0.95,0]], 1)
    assert bad["status"] == "RESIDUAL_FAILURE" and bad["bus"] == 200
    checked("tampered_vm", bad)
    bad = verify([[7,1,1],[200,0.9,1]], 1)
    assert bad["bus"] == 7 and bad["max_mismatch_pu"] < 1e-8
    checked("global_angle_rotated", bad)
    bad = verify([[7,1,0],[7,0.9,1]], 2)
    assert bad["error"] == "DUPLICATE_PHASOR"
    assert verify([[7,1,0]], 2)["error"] == "VOLTAGE_COUNT"
    forced = volt("solve", grid, "--max-it", "0", code=1)
    assert forced["status"] == "ITERATION_LIMIT" and forced["bus"] == 200
    checked("iteration_limit", forced)
    case = deepcopy(SIMPLE)
    case["branch"][0][5] = 9.5
    write(case)
    overload = verify([[7,1,0],[200,0.9,0]])
    assert overload["worst_branch"] == 1 and not overload["safe"]
    assert abs(overload["max_loading"]-(10/9.5)) < 1e-12
    checked("sending_end_thermal", overload)
    case["branch"][0][0:2] = [200,7]
    write(case)
    reverse = verify([[7,1,0],[200,0.9,0]])
    assert reverse["violations"] == overload["violations"]
    checked("receiving_end_thermal", reverse)
    case["branch"][0][5] = 0
    write(case)
    unrated = verify([[7,1,0],[200,0.9,0]])
    assert not unrated["safe"] and unrated["converged"] and not unrated["violations"]
    assert unrated["max_loading"] is None and unrated["worst_branch"] is None
    checked("unrated", unrated)
    case["branch"][0][10] = 0
    write(case)
    island = volt("solve", grid, code=1)
    assert island["bus"] == 200 and island["status"] == "ISLAND"
    checked("disconnected", island)
    case = deepcopy(SIMPLE)
    case["branch"].append([7,200,-1,0,0,20,0,0,0,0,1,-360,360])
    write(case)
    singular = volt("solve", grid, code=1)
    assert singular["bus"] == 200 and singular["status"] == "SINGULAR_JACOBIAN"
    checked("cancelled_admittance", singular)
    case = deepcopy(SIMPLE)
    case["gen"][0][5] = 1
    case["bus"][1][2] = 0
    case["bus"][1][11:13] = [1,1]
    write(case)
    exact = verify([[7,1,0],[200,1,0]])
    assert exact["safe"]
    checked("voltage_closed_interval", exact)
    # Exactly on the user-specified threshold must fail (binary fractions).
    case["baseMVA"] = 1
    case["bus"][1][2] = 2.0**-27
    write(case)
    d = volt("verify",grid,"--solution",sol,"--tol",str(2.0**-27),code=1)
    assert not d["converged"] and d["max_p_pu"] == 2.0**-27
    checked("strict_tolerance", d)
    # Verify the active set independently, without trusting any metadata.
    case = CASES / "case118.m"
    plain = volt("solve", case)
    bad = volt("verify", case, "--solution", save(sol,plain), "--q-limits",code=1)
    assert not bad["converged"] and bad["max_q_pu"] > 1e-8
    checked("ignored_q_limits",bad)


def save(path, value):
    path.write_text(json.dumps(value, allow_nan=False))
    return path


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        test(Path(folder))
