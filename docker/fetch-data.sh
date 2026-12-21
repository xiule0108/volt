#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out/qualification
python3 -B tests/fetch_cases.py
for pair in "2869 d205ccbc1c0386715393661d7bd6f1f879ebcdc5d6f0e3665fb0aaf2c4db0b64" "9241 593a58ecddb5af509ff94410a6630f81021b48fa31da0694ff516acfa9ea5f3b"; do
    read -r number digest <<< "$pair"
    name="case${number}pegase.m"
    file="out/qualification/$name"
    if ! test -e "$file"; then
        curl --retry 3 -fsSL "https://raw.githubusercontent.com/MATPOWER/matpower/1a828c7af590714499284e36ee9c81273388c594/data/$name" -o "$file.part"
        echo "$digest  $file.part" | sha256sum -c -
        mv "$file.part" "$file"
    fi
    echo "$digest  $file" | sha256sum -c -
done
