#!/usr/bin/env bash
set -euo pipefail
cd /input
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 POLARS_MAX_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export RESULTS=/results MP_ROOT=/input/matpower CASES=/input/tests/cases
export PYTHONPATH=/input/pkg:/input VOLT_PACKAGE=/input/pkg VOLT_STUDY=/input/pkg/volt
sha256sum -c INPUTS.sha256
cp INPUTS.sha256 /results/
/opt/pp/bin/python -m pip freeze >/results/dependencies.txt
export VOLT_RC5=/input/pkg/volt5
sha256sum "$VOLT_RC5" "$VOLT_STUDY" >/results/binaries.sha256
cpu=$(python -c 'import os;print(min(os.sched_getaffinity(0)))')
rc=0
taskset -c "$cpu" octave-cli --no-history --quiet --eval "addpath('/input');scale_control()" | sed -n 's/^ROW //p' > /results/scale.jsonl || rc=1
taskset -c "$cpu" octave-cli --no-history --quiet --eval "addpath('/input');markets()" | sed -n 's/^ROW //p' > /results/market.jsonl || rc=1
taskset -c "$cpu" octave-cli --no-history --quiet --eval "addpath('/input');ties()" | sed -n 's/^ROW //p' > /results/ties.jsonl || rc=1
mkdir -p /results/evidence/ledger
cd /results
for script in pp_pairs feeders tolerance; do
    taskset -c "$cpu" /opt/pp/bin/python -Bu /input/$script.py > /results/$script.jsonl || rc=1
done
taskset -c "$cpu" /opt/pp/bin/python -Bu /input/feeders.py --controls > /results/controls.jsonl || rc=1
cd /input
sha256sum -c INPUTS.sha256
cd /results
find . -type f -print0 | sort -z | xargs -0 sha256sum > /tmp/checks
mv /tmp/checks SHA256SUMS
test "$rc" -eq 0
