#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build-vita
cd build-vita
py=${PYTHON:-../../v03/.venv/bin/python}
compile_guest() {
    gcc -m32 -O2 -fno-pie -fno-stack-protector -c "$@" -o probe.o
    "$py" ../translate.py
}
echo "Input flags"
compile_guest -Dflags_probe=probe ../flags.c
sed 's/translated_probe/translated_flags/g' translated.c > flags_translated.c
echo "Arithmetic"
compile_guest ../../v03/probe.c
cmp translated.c ../../v03/translated.c || { echo "v0.3 baseline mismatch"; exit 1; }
gcc -O2 -Wall -Wno-unused-label -Wno-unused-variable -fsanitize=undefined,bounds -fno-sanitize-recover=all ../suite.c ../../v03/probe.c ../flags.c translated.c flags_translated.c -o suite
timeout 30 ./suite
# Verify diagnostics and failure status with two unsupported operations.
(
    tmp=$(mktemp -d)
    trap 'rm -f "$tmp/probe.o" "$tmp/result"; rmdir "$tmp"' EXIT
    printf '.text\n.globl probe\nprobe:\n notl %%eax\n negl %%eax\n ret\n' | as --32 -o "$tmp/probe.o"
    translator=$PWD/../translate.py
    py=$(realpath -s "$py")
    cd "$tmp"
    if "$py" "$translator" > result; then exit 1; fi
    grep -q 'Unsupported 0x0000 not ' result
    grep -q 'Unsupported 0x0002 neg ' result
    grep -q 'coverage 1/3' result
    test ! -e translated.c
    echo "Unsupported instruction diagnostics PASS"
)
