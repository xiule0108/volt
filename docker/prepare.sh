#!/usr/bin/env bash
# Run on the Docker host. All Linux tools run in the target container.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .vendor_refs out/downloads out/wheels
reference() {
    local url="https://github.com/$1.git" dest=".vendor_refs/${1##*/}" rev="$2"
    if [[ ! -d "$dest/.git" ]]; then
        git init -q "$dest"
        git -C "$dest" remote add origin "$url"
        git -C "$dest" fetch --depth=1 origin "$rev"
        git -C "$dest" checkout --detach FETCH_HEAD
    fi
    test "$(git -C "$dest" rev-parse HEAD)" = "$rev" || {
        echo "$dest must be at $rev; preserving existing checkout" >&2
        exit 1
    }
    git -C "$dest" diff --quiet HEAD -- || { echo "Modified reference: $dest" >&2; exit 1; }
    printf '%s %s\n' "$1" "$rev"
}
reference anthropics/rattle 3237c1496bb7566637d2bacf51c67d8c984d4e56
mkdir -p .vendor_refs/rattle/rattle/build

verify() {
    printf '%s  %s\n' "$1" "$2" | shasum -a 256 -c -
}
asset() {
    local file="$1" sha="$2" url="$3"
    if [[ -f "$file" ]] && verify "$sha" "$file"; then return; fi
    curl --fail --location --retry 2 --connect-timeout 20 -o "$file.part" "$url"
    verify "$sha" "$file.part"
    mv "$file.part" "$file"
}
(
    cd out/downloads
    asset bazelisk e1508323f347ad1465a887bc5d2bfb91cffc232d11e8e997b623227c6b32fb76 \
       https://github.com/bazelbuild/bazelisk/releases/download/v1.27.0/bazelisk-linux-amd64
    asset bazel-9.3.1 7f775b54bbec487efaf0f49ccda1d2ed02cd34f582edfdd6aeeec76e39ef585c \
       https://releases.bazel.build/9.3.1/release/bazel-9.3.1-linux-x86_64
    asset rattle.tar.zst fcec0b030477421eee3fcfed62a8ffec79705e6d007699c8fb0bc8937a4d7d55 \
       https://github.com/Abreto/rattle-prebuilt/releases/download/build-3237c1496/rattle-3237c1496-x86_64-linux.tar.zst
    if [[ ! -f rattle || ! -f BUILD-INFO.txt || ! -d notices ]]; then
        zstd -dc rattle.tar.zst | tar -xf - rattle notices BUILD-INFO.txt
    fi
    verify f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0 rattle
    for binary in bazelisk bazel-9.3.1 rattle; do
        [[ -x "$binary" ]] || chmod 755 "$binary"
    done
)

base=$(awk 'NR==1 {print $2}' docker/Dockerfile.dev)
proxy=()
build_proxy=()
if [[ -n "${VOLT_PROXY:-}" ]]; then
    for key in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy; do
        proxy+=(-e "$key=$VOLT_PROXY")
        build_proxy+=(--build-arg "$key=$VOLT_PROXY")
    done
fi
docker run --rm --platform=linux/amd64 ${proxy[@]+"${proxy[@]}"} \
    -v "$PWD/docker/requirements.lock:/deps.lock:ro" -v "$PWD/out/wheels:/wheels" "$base" \
    python -m pip download --disable-pip-version-check --only-binary=:all: \
      --timeout=120 --require-hashes -r /deps.lock -d /wheels
docker build --platform=linux/amd64 --progress=plain ${build_proxy[@]+"${build_proxy[@]}"} \
    -f docker/Dockerfile.dev -t volt:dev .
