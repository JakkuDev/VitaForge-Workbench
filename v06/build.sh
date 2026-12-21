#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${VITASDK:?Set VITASDK first}"
mkdir -p build-vita
{
  ./test.sh
# The native differential oracles are x86-only; verify every generated
# fixture also compiles for the Vita ARM target.
for fixture in flag8 arith32 bytes stack; do
  "$VITASDK/bin/arm-vita-eabi-gcc" -O2 -c "build-vita/$fixture/translated.c" -o "build-vita/$fixture/translated-vita.o"
done
  samples_dir=${VITA_SAMPLES_DIR:-"$(realpath -m ../../samples)"}
  cmake -S . -B build-vita -DCMAKE_TOOLCHAIN_FILE="$VITASDK/share/vita.toolchain.cmake" \
    -DVITA_SAMPLES_DIR="$samples_dir"
  cmake --build build-vita -j4
  python3 package.py build-vita/recomp_test_v061.vpk
  ./verify.sh
} 2>&1 | tee build-vita/report.log
