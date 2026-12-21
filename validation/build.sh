#!/usr/bin/env bash
set -euo pipefail
mkdir -p evidence
bazel build //:volt //:volt_proved --execution_log_json_file=/tmp/rc6-actions.json > evidence/build.log 2>&1 || { tail -30 evidence/build.log | cut -c1-210; exit 1; }
cp -L bazel-bin/volt_proved evidence/volt.tmp
mv -f evidence/volt.tmp evidence/volt
python3 docker/action_metrics.py /tmp/rc6-actions.json >evidence/actions.json
sha256sum evidence/volt
wc -c evidence/volt
tail -4 evidence/build.log
