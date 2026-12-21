#!/usr/bin/env bash
# Run from the staged bundle on the Linux Docker host.
set -euo pipefail
cd "$(dirname "$0")/../.."
export LC_ALL=C
test "$(uname -sm)" = "Linux x86_64" || { echo "Native Linux x86_64 host required" >&2; exit 2; }
docker_arch=$(docker info --format '{{.OSType}}/{{.Architecture}}')
[[ "$docker_arch" == linux/x86_64 || "$docker_arch" == linux/amd64 ]]
grep -Eq '^vendor_id[[:blank:]]*: (GenuineIntel|AuthenticAMD)$' /proc/cpuinfo
grep -qw avx2 /proc/cpuinfo && grep -qw fma /proc/cpuinfo || exit 2
if grep -Eiq 'VirtualApple|QEMU Virtual CPU|Rosetta' /proc/cpuinfo; then exit 2; fi
sha256sum -c INPUTS.sha256
mkdir results
{
    date -u '+%FT%TZ'
    uname -srm
    echo "Docker=$docker_arch"
    lscpu | grep -E '^(Architecture|CPU\(s\)|Vendor ID|Model name|Virtualization type|Hypervisor vendor|Thread\(s\) per core):'
    echo "runner_arch=${RUNNER_ARCH-local}"
    echo "run_id=${GITHUB_RUN_ID-local}"
} | tee results/host.txt
docker build --platform=linux/amd64 -f benchmarks/native/Dockerfile -t volt:measure .
docker image inspect --format '{{.Os}}/{{.Architecture}} {{.Id}}' volt:measure | tee results/image.txt
docker run --rm --platform=linux/amd64 --network=none \
  --mount "type=bind,src=$PWD,dst=/input,readonly" \
  --mount "type=bind,src=$PWD/results,dst=/results" \
  volt:measure bash /input/benchmarks/native/measure.sh
