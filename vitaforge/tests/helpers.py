"""Synthetic PE, source and VPK fixtures created in temporary test folders."""
from __future__ import annotations

import os
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent.parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))
from vita_porter import images, livearea, sfo  # noqa: E402


def _align(value: int, boundary: int = 4) -> int:
    return (value + boundary - 1) // boundary * boundary


def _put(buf: bytearray, cursor: int, data: bytes) -> tuple[int, int]:
    end = cursor + len(data)
    if end > len(buf):
        buf.extend(b"\0" * (_align(end) - len(buf)))
    buf[cursor:end] = data
    return 0x1000 + cursor, _align(end)


def make_pe(
    path: str | Path,
    *,
    machine: int = 0x14C,
    managed: bool = False,
    imports: dict[str, list[str]] | None = None,
) -> Path:
    """Create a minimal valid PE with an optional single .idata section and import table."""
    path = Path(path)
    imports = imports if imports is not None else {"KERNEL32.dll": ["CreateFileA"]}
    is_plus = machine != 0x14C
    optional_size = 0xF0 if is_plus else 0xE0
    data_dir_start = 112 if is_plus else 96
    thunk_size = 8 if is_plus else 4

    section = bytearray((len(imports) + 1) * 20)
    cursor = len(section)
    descriptors = []
    for dll, functions in imports.items():
        dll_bytes = dll.encode("ascii", "replace") + b"\0"
        dll_rva, cursor = _put(section, cursor, dll_bytes)
        cursor = _align(cursor)
        hint_rvas = []
        for function in functions:
            hint_rva, cursor = _put(section, cursor, struct.pack("<H", 0) + function.encode("ascii", "replace") + b"\0")
            cursor = _align(cursor)
            hint_rvas.append(hint_rva)
        thunk_fmt = "<Q" if is_plus else "<I"
        placed = [struct.pack(thunk_fmt, rva) for rva in hint_rvas]
        int_data = b"".join(placed) + b"\0" * thunk_size
        int_rva, cursor = _put(section, cursor, int_data)
        cursor = _align(cursor)
        iat_rva, cursor = _put(section, cursor, int_data)
        cursor = _align(cursor)
        descriptors.append((int_rva, dll_rva, iat_rva))
    for index, (int_rva, dll_rva, iat_rva) in enumerate(descriptors):
        struct.pack_into("<IIIII", section, index * 20, int_rva, 0, 0, dll_rva, iat_rva)
    raw_size = _align(max(len(section), 1), 0x200)
    section += b"\0" * (raw_size - len(section))

    headers = bytearray(0x200)
    headers[0:2] = b"MZ"
    struct.pack_into("<I", headers, 0x3C, 0x80)
    headers[0x80:0x84] = b"PE\0\0"
    characteristics = 0x0022 if is_plus else 0x0102
    struct.pack_into("<HHIIIHH", headers, 0x84, machine, 1, 0, 0, 0, optional_size, characteristics)
    opt = 0x98
    if is_plus:
        struct.pack_into("<HBBIIIII", headers, opt, 0x20B, 14, 0, 0x200, 0x200, 0, 0x1000, 0x1000)
        struct.pack_into("<Q", headers, opt + 24, 0x140000000)
        struct.pack_into("<II", headers, opt + 32, 0x1000, 0x200)
        struct.pack_into("<HHHHHH", headers, opt + 40, 6, 0, 0, 0, 6, 0)
        struct.pack_into("<I", headers, opt + 52, 0)
        struct.pack_into("<II", headers, opt + 56, 0x2000, 0x200)
        struct.pack_into("<IHH", headers, opt + 64, 0, 3, 0)
        struct.pack_into("<QQQQ", headers, opt + 72, 0x100000, 0x1000, 0x100000, 0x1000)
        struct.pack_into("<II", headers, opt + 104, 0, 16)
    else:
        struct.pack_into("<HBBIIIIII", headers, opt, 0x10B, 14, 0, 0x200, 0x200, 0, 0x1000, 0x1000, 0x1000)
        struct.pack_into("<I", headers, opt + 28, 0x400000)
        struct.pack_into("<II", headers, opt + 32, 0x1000, 0x200)
        struct.pack_into("<HHHHHH", headers, opt + 40, 6, 0, 0, 0, 6, 0)
        struct.pack_into("<I", headers, opt + 52, 0)
        struct.pack_into("<II", headers, opt + 56, 0x2000, 0x200)
        struct.pack_into("<IHH", headers, opt + 64, 0, 3, 0)
        struct.pack_into("<IIII", headers, opt + 72, 0x100000, 0x1000, 0x100000, 0x1000)
        struct.pack_into("<II", headers, opt + 88, 0, 16)
    if descriptors:
        struct.pack_into("<II", headers, opt + data_dir_start + 8, 0x1000, len(descriptors) * 20)
    if managed:
        struct.pack_into("<II", headers, opt + data_dir_start + 14 * 8, 0x1000, 0x48)

    section_header = 0x98 + optional_size
    struct.pack_into("<8sIIIIIIHHI", headers, section_header, b".idata\0\0", len(section), 0x1000, raw_size, 0x200, 0, 0, 0, 0, 0x40000040)
    path.write_bytes(bytes(headers) + bytes(section))
    return path


def make_source(root: str | Path, *, include_vulkan: bool = False) -> Path:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\nproject(SyntheticFixture C)\nadd_executable(fixture main.c)\n",
        encoding="utf-8",
    )
    extra = "#include <vulkan/vulkan.h>\nVkInstance instance;\n" if include_vulkan else "#include <GL/gl.h>\n"
    (root / "main.c").write_text(extra + "int main(void) { return 0; }\n", encoding="utf-8")
    return root


def _indexed_png(path: Path, width: int, height: int, colours: int) -> None:
    palette = b"".join(
        bytes(((index * 7) % 256, (index * 13) % 256, (index * 29) % 256)) for index in range(colours)
    )
    images.write_png(path, width, height, b"\0" * (width * height), color_type=3, bit_depth=8, palette=palette)


def make_vpk(path: str | Path, *, title_id: str = "VFTE00001", valid_livearea: bool = True) -> Path:
    path = Path(path)
    header = bytearray(0x100)
    header[0:4] = b"SCE\0"
    appinfo, elf_off = 0x80, 0x100
    struct.pack_into("<Q", header, 0x38, appinfo)
    struct.pack_into("<Q", header, 0x40, elf_off)
    struct.pack_into("<Q", header, appinfo, 0x2F00000000000002)  # safe authid
    elf = bytearray(0x20)
    elf[0:4] = b"\x7fELF"
    struct.pack_into("<H", elf, 18, 0x28)  # ARM
    eboot = bytes(header) + bytes(elf)

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        icon = tmp_path / "icon0.png"
        pic = tmp_path / "pic0.png"
        bg = tmp_path / "bg0.png"
        startup = tmp_path / "startup.png"
        _indexed_png(icon, 128, 128, 4)
        _indexed_png(pic, 960, 544, 256)
        _indexed_png(bg, 840, 500, 4)
        _indexed_png(startup, 280, 158, 4)
        param = sfo.build({
            "TITLE_ID": title_id,
            "TITLE": "VitaForge fixture",
            "APP_VER": "01.00",
            "ATTRIBUTE2": 0,
        })
        template = livearea.TEMPLATE.format(style="a1").encode("utf-8")
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("eboot.bin", eboot)
            archive.writestr("sce_sys/param.sfo", param)
            if valid_livearea:
                archive.writestr("sce_sys/icon0.png", icon.read_bytes())
                archive.writestr("sce_sys/pic0.png", pic.read_bytes())
                archive.writestr("sce_sys/livearea/contents/bg0.png", bg.read_bytes())
                archive.writestr("sce_sys/livearea/contents/startup.png", startup.read_bytes())
                archive.writestr("sce_sys/livearea/contents/template.xml", template)
            else:
                archive.writestr("readme.txt", "synthetic fixture")
    return path


def make_unsafe_vpk(path: str | Path) -> Path:
    path = Path(path)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("sce_sys/../invalid", b"")
    return path


def icacls(*arguments):
    return subprocess.run(["icacls", *map(str, arguments)], check=True, capture_output=True).stdout


def permissions(path):
    """What icacls says about a file or folder, without its path."""
    return icacls(path).replace(os.fsencode(str(path)), b"").split()
