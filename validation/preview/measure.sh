#!/usr/bin/env bash
set -euo pipefail
cd /input
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 POLARS_MAX_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export RESULTS=/results PYTHONPATH=/input/adapters:/input VOLT_STUDY=/input/adapters/volt
sha256sum -c INPUTS.sha256
cp INPUTS.sha256 /results/
sha256sum "$VOLT_STUDY" >/results/binary.sha256
/opt/py/bin/python -m pip freeze > /results/pypsa.txt
/opt/mcp/bin/python -m pip freeze > /results/mcp.txt
"$VOLT_STUDY" --version
rc=0
run_on_one_cpu() {
    "$1" -Bu -c 'import os,sys,runpy; os.sched_setaffinity(0, {min(os.sched_getaffinity(0))}); sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0], run_name="__main__")' "${@:2}"
}
run_on_one_cpu /opt/py/bin/python /input/native_pairs.py |tee /results/pairs.jsonl || rc=1
run_on_one_cpu /opt/py/bin/python /input/storage_cases.py 100-168-grid 100-168-vary 1000-168-feeder 1000-168-vary |tee /results/storage.jsonl || rc=1
mkdir -p /tmp/study/out /tmp/study/evidence
cd /tmp/study
ln -s /input/adapters adapters
ln -s /input/study study
/opt/mcp/bin/python -Bu /input/mcp_cases.py script || rc=1
if test -e evidence/mcp/script.json; then cp evidence/mcp/script.json /results/mcp.json; fi
cd /input
sha256sum -c INPUTS.sha256
cd /results
python - <<'PY' || rc=1
import json
a=[json.loads(q) for q in open('storage.jsonl')]
assert len(a)==4 and all(x['task']=='storage' and x['objective_and_feasibility'] for x in a),a
PY
find . -type f -print0 | sort -z | xargs -0 sha256sum > /tmp/checks
mv /tmp/checks SHA256SUMS
test "$rc" -eq 0
