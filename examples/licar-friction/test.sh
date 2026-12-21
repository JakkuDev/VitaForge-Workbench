#!/usr/bin/env bash
set -euo pipefail

source=$(cd "$(dirname "$0")" && pwd)
core=$(cd "$source/../.." && pwd)
python=${PYTHON:-"$core/v03/.venv/bin/python"}
build=$(mktemp -d)
trap 'rm -rf -- "$build"' EXIT
cd "$build"

gcc -m32 -march=i386 -std=c99 -O0 -fno-pie -fno-stack-protector \
    -fomit-frame-pointer -c "$source/probe.c" -o probe.o
"$python" "$core/v06/translate.py"
for bits in 32 64; do
    gcc -m"$bits" -std=c99 -O2 -fsanitize=undefined,bounds -fno-sanitize-recover=all \
        "$source/probe.c" "$source/check.c" translated.c -o "check$bits"
    "./check$bits"
done
