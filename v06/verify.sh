#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 - <<'PY'
from zipfile import ZipFile
from pathlib import Path
from hashlib import sha256
p = Path("build-vita/recomp_test_v061.vpk")
with ZipFile(p) as z:
    if z.testzip() or len(z.namelist()) != 2 or set(z.namelist()) != {"eboot.bin","sce_sys/param.sfo"}:
        raise SystemExit("Unexpected package contents or bad CRC")
    if not z.read("eboot.bin").startswith(b"SCE\x00") or b"RECP00601" not in z.read("sce_sys/param.sfo"):
        raise SystemExit("Bad executable or title ID")
print("Verified", p, sha256(p.read_bytes()).hexdigest())
PY
