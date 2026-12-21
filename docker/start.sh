#!/usr/bin/env bash
# Run on the Docker host after prepare.sh. Bind mounts refer to this machine.
set -euo pipefail
cd "$(dirname "$0")/.."
name=${VOLT_CONTAINER:-volt-dev}
cache=${VOLT_CACHE:-volt-bazel}
if docker container inspect "$name" >/dev/null 2>&1; then
    # BuildKit regenerates the provenance record on every build. Compare the
    # runnable platform manifest rather than the index that also contains it.
    running=$(docker inspect -f '{{.Image}}' "$name")
    if [[ "$running" != "$(docker image inspect -f '{{.Id}}' volt:dev)" ]]; then
        actual=$(docker inspect -f '{{.ImageManifestDescriptor.Digest}}' "$name")
        expected=$(docker image inspect --platform=linux/amd64 -f '{{.Id}}' volt:dev)
        [[ "$actual" = "$expected" ]] || {
            echo "Container $name uses $actual; choose a new VOLT_CONTAINER for $expected" >&2
            exit 1
        }
    fi
    test "$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/work"}}{{.Source}}{{end}}{{end}}' "$name")" = "$PWD"
    if [[ "$(docker inspect -f '{{.State.Running}}' "$name")" != true ]]; then
        docker start "$name" >/dev/null
    fi
else
    proxy=()
    if [[ -n "${VOLT_PROXY:-}" ]]; then
        for key in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy; do
            proxy+=(-e "$key=$VOLT_PROXY")
        done
    fi
    docker run --platform=linux/amd64 --init --name "$name" -d ${proxy[@]+"${proxy[@]}"} \
        -v "$PWD:/work" -v "$PWD/.vendor_refs:/work/.vendor_refs:ro" \
        -v "$PWD/out/downloads:/work/.vendor_refs/rattle/rattle/build:ro" \
        -v "$cache:/root/.cache" -w /work volt:dev sleep infinity
fi
docker exec "$name" bash docker/check-platform.sh
docker exec "$name" python -c 'import platform,pandapower,numpy,scipy,numba;print(platform.machine(),pandapower.__version__,numpy.__version__,scipy.__version__,numba.__version__)'
