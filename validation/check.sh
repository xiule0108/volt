#!/usr/bin/env bash
set -eu
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1 POLARS_MAX_THREADS=1
export PYTHONPATH="$PWD/adapters:$PWD/study:$PWD/tests:$PWD/validation"
export VOLT_STUDY="$PWD/evidence/volt" VOLT="$PWD/evidence/volt" BUS_OUTPUT="$PWD/evidence/per_bus"
mkdir -p "$BUS_OUTPUT" out
python3 -B benchmarks/profiles.py
: >evidence/checks.tsv
check() {
    name="$1"; shift
    python3 -Bu "$@" >"evidence/$name.jsonl" 2>"out/$name.err" && rc=0 || rc=$?
    printf '%s\t%s\n' "$name" "$rc" | tee -a evidence/checks.tsv
}
check switches validation/switches.py
check identity tests/compare_builds.py bazel-bin/volt evidence/volt
check stream-identity tests/check_replay_stream.py bazel-bin/volt evidence/volt
for name in pf batch faults ybus; do check "$name" "tests/check_$name.py"; done
check pegase benchmarks/qualification/pegase.py
check ledger validation/ledger_cases.py
check bridge study/check_bridges.py pp
check study study/check.py
check stress_linear tests/extended/stress_linear.py
check stress_pp tests/extended/stress_pp.py
check fault validation/shortcircuit.py
awk '$2!=0{exit 1}' evidence/checks.tsv
python3 -B - <<'PYTHON'
import json
from pathlib import Path
for name,expected in [('ledger',12),('switches',175),('fault',5)]:
    d=[json.loads(x) for x in Path('evidence/'+name+'.jsonl').read_text().splitlines()]
    if len(d)!=expected or not all(x['passed'] for x in d):
        raise SystemExit(f'Failed checks: {name}')
for name in ('stress_pp','stress_linear'):
    if not json.loads(Path('evidence/'+name+'.jsonl').read_text().splitlines()[-1])['complete']:
        raise SystemExit(name+' incomplete')
PYTHON
