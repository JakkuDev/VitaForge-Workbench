"""Deterministic malformed ELF diagnostics using a trusted assembled fixture."""

import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


translator, fixture = map(Path, sys.argv[1:])
original = fixture.read_bytes()
section_offset = struct.unpack_from("<I", original, 32)[0]


def patch(offset, fmt, value):
    modified = bytearray(original)
    struct.pack_into("<" + fmt, modified, offset, value)
    return modified


cases = (
    ("invalid magic", b"not an ELF object", "Magic number does not match"),
    ("wrong machine", patch(18, "H", 62), "little-endian ELF32 i386"),
    ("executable", patch(16, "H", 2), "relocatable ELF object"),
    ("section header truncation", original[:section_offset + 40], "section table extends beyond"),
    ("missing probe", original.replace(b"\x00probe\x00", b"\x00other\x00"), "one probe symbol"),
)
with TemporaryDirectory() as directory:
    root = Path(directory)
    for name, data, expected in cases:
        (root / "probe.o").write_bytes(data)
        result = subprocess.run(
            [sys.executable, "-O", translator], cwd=root, capture_output=True, text=True, timeout=10,
        )
        if (result.returncode != 1 or expected not in result.stdout or result.stderr
                or (root / "translated.c").exists()):
            sys.exit(f"{name} diagnostics FAIL: {result.stdout}{result.stderr}")
print(f"Malformed ELF diagnostics: {len(cases)} checks passed")
