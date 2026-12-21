"""Give the VitaSDK-generated probe package deterministic ZIP metadata."""

import os
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

path = Path(sys.argv[1])
entries = ("sce_sys/param.sfo", "eboot.bin")
with ZipFile(path) as source:
    if sorted(source.namelist()) != sorted(entries):
        sys.exit("Unexpected VitaSDK package contents")
    contents = {name: source.read(name) for name in entries}

# This small test package fits comfortably without compression and avoids zlib variance.
with tempfile.TemporaryDirectory(prefix=".vpk-", dir=path.parent) as temporary:
    output = Path(temporary) / path.name
    with ZipFile(output, "w") as archive:
        for name, contents_bytes in contents.items():
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, contents_bytes)
    os.replace(output, path)
