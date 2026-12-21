#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build-vita
cd build-vita
py=${PYTHON:-../../v03/.venv/bin/python}
gcc -m32 -O2 -fno-pie -fno-stack-protector -c ../../v03/probe.c -o probe.o
"$py" ../../v03/translate.py
cmp translated.c ../../v03/translated.c || { echo 'Translation changed from v0.3. Review before updating baseline.'; exit 1; }
gcc -O2 -Wall -Wno-unused-label -Wno-unused-variable -fsanitize=undefined,bounds -fno-sanitize-recover=all ../suite.c ../../v03/probe.c translated.c -o suite
timeout 30 ./suite
