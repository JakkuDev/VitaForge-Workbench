#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${VITASDK:?Set VITASDK first}"
mkdir -p build-vita
{
  ./test.sh
  cmake -S . -B build-vita -DCMAKE_TOOLCHAIN_FILE="$VITASDK/share/vita.toolchain.cmake"
  cmake --build build-vita -j4
  ./verify.sh
} 2>&1 | tee build-vita/report.log
