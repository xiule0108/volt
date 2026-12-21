#!/usr/bin/env bash
set -euo pipefail
test "$(uname -m)" = x86_64
test "$(uname -s)" = Linux
mkdir -p out
gcc -O2 -std=c11 -D_GNU_SOURCE -mavx2 -mfma -Wall -Wextra -Werror \
  docker/check-platform.c -o /tmp/volt-platform
objdump -d /tmp/volt-platform | grep -E 'vpmulld|vfm(sub|add)'
/tmp/volt-platform
sha256sum /opt/rattle /opt/bazel-9.3.1 /usr/local/bin/bazel
cmp /opt/rattle .vendor_refs/rattle/rattle/build/rattle
