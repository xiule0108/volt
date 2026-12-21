#!/usr/bin/env bash
set -euo pipefail
cd /input
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=/input/pkg:/input VOLT_STUDY=/input/pkg/volt VOLT_RC5=/input/pkg/volt5
sha256sum -c INPUTS.sha256
cp INPUTS.sha256 /results/
python -m pip freeze >/results/dependencies.txt
sha256sum "$VOLT_RC5" "$VOLT_STUDY" >/results/binaries.sha256
rc=0
python -Bu -c 'import os,runpy; os.sched_setaffinity(0,{min(os.sched_getaffinity(0))}); runpy.run_path("/input/latency.py",run_name="__main__")' >/results/latency.jsonl || rc=1
cd /results
find . -type f -print0 | sort -z | xargs -0 sha256sum > /tmp/checks
mv /tmp/checks SHA256SUMS
test "$rc" -eq 0
