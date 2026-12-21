#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
./verify.sh
store=$(wslpath -u "$(cmd.exe /d /c 'echo %APPDATA%' 2>/dev/null | tr -d '\r')")
python3 - "$store/Vita3K/Vita3K/ux0/app/RECP00601" <<'PY'
from pathlib import Path
from zipfile import ZipFile
import sys
with ZipFile('build-vita/recomp_test_v061.vpk') as z:
    for name in ('eboot.bin','sce_sys/param.sfo'):
        path = Path(sys.argv[1])/name
        if not path.exists() or path.read_bytes() != z.read(name):
            sys.exit('Use Vita3K File > Install Archive for the latest VPK first')
print('RECP00601 matches build')
PY
if [[ ${1:-} == --check ]]; then exit 0; fi
if tasklist.exe /FI 'IMAGENAME eq Vita3K.exe' | grep -qi 'Vita3K.exe'; then
    echo 'Already open. Select Recompilation Test v0.6.1 in Vita3K.'
    exit 0
fi
cd /mnt/c/Vita3K
exec ./Vita3K.exe -r RECP00601
