"""Home screen (LiveArea) pictures for a drafted build, made from the game's own icon and title picture.

The Vita refuses to install a package whose pictures have the wrong size or format, so every picture is made
here to the exact form it wants. Only Python's standard library is used: no picture tool has to be installed.
Pictures in the source are untrusted, so sizes are checked before anything is unpacked, and one that cannot be
read is passed over. With no usable picture, a plain tile with the game's first letter is drawn.
"""
from __future__ import annotations

import colorsys
import hashlib
import re
import struct
import sys
import zlib
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent.parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

from vita_porter import livearea  # noqa: E402
from vita_porter.images import CHANNELS, PNG_SIG, write_png  # noqa: E402

ART_DIR = "sce_sys"  # in the build: the finished pictures
OWN_DIR = "home-screen"  # in the source's draft folder: the person's own icon.png and background.png
TEMPLATE = "livearea/contents/template.xml"
ART_FILES = (*livearea.SPEC, TEMPLATE)
PICTURE_EXT = {".png", ".bmp", ".ico"}
MAX_PIXELS = 1920 * 1088
MAX_FILE_BYTES = 12 << 20
MAX_TRIES = 6  # pictures opened for one purpose before giving up
SKIPPED_FOLDERS = {"test", "tests", "example", "examples", "doc", "docs"}


class Picture:
    """Rows of red, green, blue and alpha, one byte each."""

    def __init__(self, width: int, height: int, pixels: bytes | bytearray):
        self.width, self.height, self.pixels = width, height, pixels


# ---------------------------------------------------------------- reading

def _check_size(width: int, height: int) -> None:
    if not (0 < width and 0 < height and width * height <= MAX_PIXELS):
        raise ValueError("the picture is empty or too large")


def _unfiltered(raw: bytes, height: int, stride: int, step: int) -> list[bytes]:
    rows, before = [], bytes(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind, row = raw[start], bytearray(raw[start + 1:start + 1 + stride])
        if kind == 1:
            for i in range(step, stride):
                row[i] = (row[i] + row[i - step]) & 255
        elif kind == 2:
            row = bytearray([(a + b) & 255 for a, b in zip(row, before)])
        elif kind == 3:
            for i in range(stride):
                row[i] = (row[i] + ((row[i - step] if i >= step else 0) + before[i] >> 1)) & 255
        elif kind == 4:
            for i in range(stride):
                left, corner = (row[i - step], before[i - step]) if i >= step else (0, 0)
                up = before[i]
                a, b, c = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)
                row[i] = (row[i] + (left if a <= b and a <= c else up if b <= c else corner)) & 255
        elif kind:
            raise ValueError("unknown PNG filter")
        before = bytes(row)
        rows.append(before)
    return rows


def read_png(data: bytes) -> Picture:
    if not data.startswith(PNG_SIG):
        raise ValueError("not a PNG file")
    header = palette = clear = None
    packed, at = [], 8
    while at + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body[:13])
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            clear = body
        elif kind == b"IDAT":
            packed.append(body)
        elif kind == b"IEND":
            break
        at += 12 + length
    if not header:
        raise ValueError("PNG without a header")
    width, height, depth, color, _, _, interlaced = header
    _check_size(width, height)
    if interlaced or color not in CHANNELS or depth not in (1, 2, 4, 8, 16) or (depth < 8 and color not in (0, 3)):
        raise ValueError("a kind of PNG that is not supported")
    channels = CHANNELS[color]
    stride = (width * channels * depth + 7) // 8
    size = (stride + 1) * height
    raw = zlib.decompressobj().decompress(b"".join(packed), size)  # never more than the header promises
    if len(raw) < size:
        raise ValueError("the PNG is cut short")
    rows = _unfiltered(raw, height, stride, max(1, channels * depth // 8))
    if depth == 16:
        rows = [row[::2] for row in rows]
        if clear and color in (0, 2):
            clear = None  # one exact 16-bit colour, which the 8-bit copy cannot tell apart
    elif depth < 8:
        mask, shifts = (1 << depth) - 1, range(8 - depth, -1, -depth)
        rows = [bytes([byte >> shift & mask for byte in row for shift in shifts][:width]) for row in rows]
    samples = b"".join(rows)
    out = bytearray(b"\xff" * (width * height * 4))
    if color == 3:
        if not palette:
            raise ValueError("PNG without its palette")
        palette = palette.ljust(768, b"\0")
        for channel in range(3):
            out[channel::4] = samples.translate(palette[channel:768:3])
        if clear:
            out[3::4] = samples.translate(clear[:256].ljust(256, b"\xff"))
    elif color in (0, 4):
        gray = samples[::channels]
        if color == 0 and clear and len(clear) >= 2:
            out[3::4] = gray.translate(bytes(0 if value == clear[1] else 255 for value in range(256)))
        if depth < 8:
            gray = gray.translate(bytes(min(255, value * 255 // ((1 << depth) - 1)) for value in range(256)))
        for channel in range(3):
            out[channel::4] = gray
        if color == 4:
            out[3::4] = samples[1::2]
    else:
        for channel in range(channels):
            out[channel::4] = samples[channel::channels]
        if color == 2 and clear and len(clear) >= 6:
            key = (clear[1], clear[3], clear[5])
            out[3::4] = bytes(0 if pixel == key else 255
                              for pixel in zip(samples[::3], samples[1::3], samples[2::3]))
    return Picture(width, height, out)


def read_bmp(data: bytes, in_icon: bool = False) -> Picture:
    """An uncompressed Windows bitmap, or the headerless one inside an .ico file."""
    if not in_icon and data[:2] != b"BM":
        raise ValueError("not a BMP file")
    start = 0 if in_icon else 14
    head, width, height, _, depth, packing = struct.unpack("<IiiHHI", data[start:start + 20])
    used = struct.unpack("<I", data[start + 32:start + 36])[0] if head >= 40 else 0
    downwards, height = height < 0, abs(height)
    if in_icon:
        height //= 2  # the second half is the icon's mask
    _check_size(width, height)
    if head < 40 or depth not in (1, 4, 8, 24, 32) or packing not in ((0, 3) if depth == 32 else (0,)):
        raise ValueError("a kind of BMP that is not supported")
    palette = b""
    at = start + head + (12 if packing == 3 and head == 40 else 0)
    if depth <= 8:
        palette = data[at:at + 4 * min(used or 1 << depth, 256)]
        at += len(palette)
    if not in_icon:
        at = struct.unpack("<I", data[10:14])[0]
    stride = (width * depth + 31) // 32 * 4
    if len(data) < at + stride * height:
        raise ValueError("the BMP is cut short")
    out = bytearray(b"\xff" * (width * height * 4))
    tables = [palette[channel::4].ljust(256, b"\0") for channel in (2, 1, 0)]
    any_alpha = False
    for y in range(height):
        row = data[at + stride * y:at + stride * (y + 1)]
        to = (y if downwards else height - 1 - y) * width * 4
        if depth <= 8:
            if depth < 8:
                mask, shifts = (1 << depth) - 1, range(8 - depth, -1, -depth)
                row = bytes(byte >> shift & mask for byte in row for shift in shifts)
            for channel in range(3):
                out[to + channel:to + width * 4:4] = row[:width].translate(tables[channel])
        else:
            step = depth // 8
            for channel in range(3):
                out[to + channel:to + width * 4:4] = row[2 - channel:width * step:step]
            if in_icon and depth == 32:
                alpha = row[3:width * 4:4]
                any_alpha = any_alpha or any(alpha)
                out[to + 3:to + width * 4:4] = alpha
    if in_icon and not any_alpha:  # an older icon: the mask says what is see-through
        mask_at, mask_stride = at + stride * height, (width + 31) // 32 * 4
        for y in range(height):
            row = data[mask_at + mask_stride * y:mask_at + mask_stride * (y + 1)].ljust(mask_stride, b"\0")
            to = (height - 1 - y) * width * 4
            out[to + 3:to + width * 4:4] = bytes(0 if row[x >> 3] >> (7 - (x & 7)) & 1 else 255 for x in range(width))
    return Picture(width, height, out)


def read_ico(data: bytes) -> Picture:
    """The largest picture in a Windows icon."""
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    if reserved or kind != 1 or not count:
        raise ValueError("not an icon file")
    entries = []
    for index in range(min(count, 64)):
        entry = data[6 + 16 * index:22 + 16 * index]
        width, _, _, _, _, depth, size, offset = struct.unpack("<BBBBHHII", entry)
        entries.append((width or 256, depth, offset, size))
    _, _, offset, size = max(entries)
    body = data[offset:offset + size]
    return read_png(body) if body.startswith(PNG_SIG) else read_bmp(body, in_icon=True)


def read_picture(path: Path) -> Picture:
    """Raises ValueError for a picture that cannot be used."""
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("not a file, or too large")
        data = path.read_bytes()
        if data.startswith(PNG_SIG):
            return read_png(data)
        return read_bmp(data) if data[:2] == b"BM" else read_ico(data)
    except (OSError, struct.error, IndexError, zlib.error) as exc:
        raise ValueError(f"the picture could not be read: {exc}") from exc


# ---------------------------------------------------------------- drawing

def _steps(source: int, wanted: int, start: float, length: float) -> list[list[tuple[int, float]]]:
    """For each wanted pixel, the source pixels it covers and their shares."""
    scale, out = length / wanted, []
    for index in range(wanted):
        if scale >= 1:
            low, high = start + index * scale, start + (index + 1) * scale
        else:
            centre = start + (index + 0.5) * scale
            low, high = centre - 0.5, centre + 0.5
        shares: dict[int, float] = {}
        for at in range(int(low // 1), int(-(-high // 1))):
            share = min(high, at + 1) - max(low, at)
            if share > 1e-6:
                at = min(max(at, 0), source - 1)
                shares[at] = shares.get(at, 0) + share
        total = sum(shares.values())
        out.append([(at, share / total) for at, share in shares.items()])
    return out


def scaled(picture: Picture, width: int, height: int, cover: bool = False) -> Picture:
    """The picture at another size; with cover, cropped around its centre to the new shape."""
    left = top = 0.0
    across, down = float(picture.width), float(picture.height)
    if cover:
        if across * height > down * width:
            across = down * width / height
            left = (picture.width - across) / 2
        else:
            down = across * height / width
            top = (picture.height - down) / 2
    columns = _steps(picture.width, width, left, across)
    lines = _steps(picture.height, height, top, down)
    first, last = min(at for at, _ in lines[0]), max(at for at, _ in lines[-1])
    stride, pixels = picture.width * 4, picture.pixels
    see_through = min(pixels[3::4]) < 255
    narrowed: dict[int, list[list[float]]] = {}
    for y in range(first, last + 1):
        row = pixels[y * stride:(y + 1) * stride]
        channels = [row[channel::4] for channel in range(4 if see_through else 3)]
        if see_through:  # a clear pixel's colour must not show at the edges
            alpha = channels[3]
            channels[:3] = [[value * a / 255 for value, a in zip(channel, alpha)] for channel in channels[:3]]
        narrowed[y] = [[sum([channel[at] * share for at, share in column]) for column in columns]
                       for channel in channels]
    out = bytearray(b"\xff" * (width * height * 4))
    for y, line in enumerate(lines):
        mixed = []
        for channel in range(4 if see_through else 3):
            parts = [narrowed[at][channel] for at, _ in line]
            shares = [share for _, share in line]
            mixed.append(parts[0] if len(parts) == 1 else
                         [sum([value * share for value, share in zip(values, shares)]) for values in zip(*parts)])
        if see_through:
            mixed[:3] = [[value * 255 / a if a > 0.5 else 0 for value, a in zip(channel, mixed[3])]
                         for channel in mixed[:3]]
        for channel, values in enumerate(mixed):
            out[y * width * 4 + channel:(y + 1) * width * 4:4] = bytes([min(255, int(value + 0.5)) for value in values])
    return Picture(width, height, out)


def _gradient(width: int, height: int, top: tuple, bottom: tuple) -> Picture:
    rows = []
    for y in range(height):
        part = y / max(1, height - 1)
        rows.append(bytes([*(int(a + (b - a) * part + 0.5) for a, b in zip(top, bottom)), 255]) * width)
    return Picture(width, height, bytearray(b"".join(rows)))


def _paste(onto: Picture, picture: Picture, left: int, top: int) -> None:
    for y in range(picture.height):
        row = picture.pixels[y * picture.width * 4:(y + 1) * picture.width * 4]
        start = ((top + y) * onto.width + left) * 4
        alpha = row[3::4]
        for channel in range(3):
            place = slice(start + channel, start + picture.width * 4, 4)
            onto.pixels[place] = bytes([(new * a + old * (255 - a) + 127) // 255
                                        for new, old, a in zip(row[channel::4], onto.pixels[place], alpha)])


# Capital letters and digits, 5 by 7, one number for each row.
_LETTERS = {
    "A": (14, 17, 17, 31, 17, 17, 17), "B": (30, 17, 17, 30, 17, 17, 30), "C": (14, 17, 16, 16, 16, 17, 14),
    "D": (30, 17, 17, 17, 17, 17, 30), "E": (31, 16, 16, 30, 16, 16, 31), "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (14, 17, 16, 23, 17, 17, 15), "H": (17, 17, 17, 31, 17, 17, 17), "I": (14, 4, 4, 4, 4, 4, 14),
    "J": (7, 2, 2, 2, 2, 18, 12), "K": (17, 18, 20, 24, 20, 18, 17), "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17), "N": (17, 25, 21, 19, 17, 17, 17), "O": (14, 17, 17, 17, 17, 17, 14),
    "P": (30, 17, 17, 30, 16, 16, 16), "Q": (14, 17, 17, 17, 21, 18, 13), "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (15, 16, 16, 14, 1, 1, 30), "T": (31, 4, 4, 4, 4, 4, 4), "U": (17, 17, 17, 17, 17, 17, 14),
    "V": (17, 17, 17, 17, 17, 10, 4), "W": (17, 17, 17, 21, 21, 27, 17), "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4), "Z": (31, 1, 2, 4, 8, 16, 31), "0": (14, 17, 19, 21, 25, 17, 14),
    "1": (4, 12, 4, 4, 4, 4, 14), "2": (14, 17, 1, 6, 8, 16, 31), "3": (30, 1, 1, 14, 1, 1, 30),
    "4": (2, 6, 10, 18, 31, 2, 2), "5": (31, 16, 30, 1, 1, 17, 14), "6": (14, 16, 16, 30, 17, 17, 14),
    "7": (31, 1, 2, 4, 8, 8, 8), "8": (14, 17, 17, 14, 17, 17, 14), "9": (14, 17, 17, 15, 1, 1, 14),
    " ": (0,) * 7, "-": (0, 0, 0, 14, 0, 0, 0), ".": (0, 0, 0, 0, 0, 12, 12),
}


def _write(onto: Picture, text: str, top: int, size: int) -> None:
    """The text, centred, with letters 7 * size high."""
    text = "".join(letter for letter in text.upper() if letter in _LETTERS).strip()
    width = (len(text) * 6 - 1) * size
    if not text or width > onto.width:
        return
    left = (onto.width - width) // 2
    for index, letter in enumerate(text):
        for y, row in enumerate(_LETTERS[letter]):
            for x in range(5):
                if row >> (4 - x) & 1:
                    for line in range(size):
                        at = ((top + y * size + line) * onto.width + left + (index * 6 + x) * size) * 4
                        onto.pixels[at:at + size * 4] = b"\xf4\xf6\xfa\xff" * size


def _name_size(name: str, width: int, largest: int) -> int:
    letters = max(1, len(name))
    return max(1, min(largest, width // (letters * 6)))


def _colours(icon: Picture | None, name: str) -> tuple[tuple, tuple]:
    """A dark pair for plain backgrounds: the icon's main colour, or one that belongs to the name."""
    if icon:
        small = scaled(icon, 16, 16)
        totals, weight = [0.0, 0.0, 0.0], 0.0
        for at in range(0, len(small.pixels), 4):
            red, green, blue, alpha = small.pixels[at:at + 4]
            share = alpha * (8 + max(red, green, blue) - min(red, green, blue))
            totals = [total + value * share for total, value in zip(totals, (red, green, blue))]
            weight += share
        hue, depth, _ = colorsys.rgb_to_hsv(*(total / max(weight, 1) / 255 for total in totals))
    else:
        hue, depth = hashlib.sha256(name.encode("utf-8", "replace")).digest()[0] / 256, 0.6
    depth = min(depth, 0.6)
    return tuple(tuple(int(value * 255) for value in colorsys.hsv_to_rgb(hue, depth, light)) for light in (0.42, 0.14))


# ---------------------------------------------------------------- saving

def _indexed(picture: Picture) -> tuple[bytes, bytes]:
    """(palette of 256 colours, one byte for each pixel). Exact when the picture has few enough colours."""
    pixels = picture.pixels
    colours = list(zip(pixels[::4], pixels[1::4], pixels[2::4]))
    distinct = sorted(set(colours))
    if len(distinct) <= 256:
        place = {colour: index for index, colour in enumerate(distinct)}
        chosen = distinct
    else:  # median cut over the colours, grouped in steps of 8
        groups: dict[tuple, list[int]] = {}
        for colour in colours:
            group = groups.setdefault((colour[0] >> 3, colour[1] >> 3, colour[2] >> 3), [0, 0, 0, 0])
            group[0] += 1
            group[1] += colour[0]
            group[2] += colour[1]
            group[3] += colour[2]
        entries = [(key, n, r / n, g / n, b / n) for key, (n, r, g, b) in sorted(groups.items())]

        def spread(box):
            """How much is lost by giving the whole box one colour, and along which channel most."""
            count = sum(entry[1] for entry in box)
            lost = []
            for channel in (2, 3, 4):
                mean = sum(entry[1] * entry[channel] for entry in box) / count
                lost.append(sum(entry[1] * (entry[channel] - mean) ** 2 for entry in box))
            return max(lost), lost.index(max(lost)) + 2

        boxes = [(*spread(entries), entries)]
        while len(boxes) < 256:
            worst = max(range(len(boxes)), key=lambda index: (len(boxes[index][2]) > 1, boxes[index][0]))
            _, channel, box = boxes[worst]
            if len(box) < 2:
                break
            box = sorted(box, key=lambda entry: (entry[channel], entry[0]))
            half, seen, cut = sum(entry[1] for entry in box) / 2, 0, 1
            for index, entry in enumerate(box[:-1]):
                seen += entry[1]
                cut = index + 1
                if seen >= half:
                    break
            boxes[worst] = (*spread(box[:cut]), box[:cut])
            boxes.append((*spread(box[cut:]), box[cut:]))
        chosen, near = [], {}
        for index, (_, _, box) in enumerate(boxes):
            count = sum(entry[1] for entry in box)
            chosen.append(tuple(int(sum(entry[1] * entry[channel] for entry in box) / count + 0.5)
                                for channel in (2, 3, 4)))
            near.update((entry[0], index) for entry in box)
        place = {colour: near[colour[0] >> 3, colour[1] >> 3, colour[2] >> 3] for colour in distinct}
    palette = b"".join(bytes(colour) for colour in chosen).ljust(768, b"\0")
    return palette, bytes([place[colour] for colour in colours])


def _save(picture: Picture, path: Path) -> None:
    palette, pixels = _indexed(picture)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_png(path, picture.width, picture.height, pixels, color_type=3, palette=palette)


def make(out: Path, name: str, icon: Picture | None = None, title: Picture | None = None) -> None:
    """Write the four pictures and the page that places them into out (a sce_sys folder)."""
    top, bottom = _colours(icon, name)

    def with_icon(width: int, height: int, side: int, named: bool) -> Picture:
        picture = _gradient(width, height, top, bottom)
        size = _name_size(name, width - 24, 6 if width > 400 else 2) if named else 0
        gap = 10 * size // 2
        start = (height - side - (gap + 7 * size if named else 0)) // 2
        if icon:
            longest = max(icon.width, icon.height)
            across, down = (max(1, round(length * side / longest)) for length in (icon.width, icon.height))
            _paste(picture, scaled(icon, across, down), (width - across) // 2, start + (side - down) // 2)
        else:
            letter = next((c for c in name.upper() if c in _LETTERS and c.isalnum()), "V")
            _write(picture, letter, start, side // 7)
        if named:
            _write(picture, name, start + side + gap, size)
        return picture

    solid = icon and min(icon.pixels[3::4]) == 255
    tile = scaled(icon, 128, 128, cover=True) if solid else with_icon(128, 128, 100 if icon else 84, False)
    _save(tile, out / "icon0.png")
    if title:
        _save(scaled(title, 960, 544, cover=True), out / "pic0.png")
        _save(scaled(title, 840, 500, cover=True), out / "livearea/contents/bg0.png")
    else:
        _save(with_icon(960, 544, 196, True), out / "pic0.png")
        _save(_gradient(840, 500, top, bottom), out / "livearea/contents/bg0.png")
    _save(with_icon(280, 158, 98, True), out / "livearea/contents/startup.png")
    (out / TEMPLATE).write_text(livearea.TEMPLATE.format(style="a1"), encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- choosing

def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _slug(name: str) -> str:
    """The game's name as a picture is likely to spell it: "Gigalomania-1.0" gives "gigalomania"."""
    return _plain(without_version(name))


_TITLES = ("titlescreen", "title", "splashscreen", "splash", "mainmenu", "menubackground", "menubg", "background", "cover")


def without_version(name: str) -> str:
    """"gigalomania-1.0" is shown as "gigalomania"."""
    return re.sub(r"(?<=\w)[-_ ]v?\d+(\.\d+)+.*$", "", name)


def desktop_entry(root: Path, files: list[Path], name: str) -> tuple[str | None, str | None]:
    """(name, icon) from the menu entry a Linux game brings, if that is for this game."""
    for path in sorted(p for p in files if p.suffix.lower() == ".desktop")[:20]:
        try:
            if path.is_symlink() or path.stat().st_size > 65536:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        found = dict(re.findall(r"(?m)^(Name|Icon)[ \t]*=[ \t]*(.+?)[ \t\r]*$", text))
        if found.get("Name") and _plain(found["Name"]) == _slug(name):
            icon = found.get("Icon", "").replace("\\", "/").rsplit("/", 1)[-1]
            return found["Name"], re.sub(r"\.(png|xpm|svg|ico)$", "", icon) or None
    return None, None


def game_name(root: Path, files: list[Path], name: str) -> str:
    """The name for the Vita's home screen."""
    listed = desktop_entry(root, files, name)[0]
    return re.sub(r"[^A-Za-z0-9 ._-]", "", listed or without_version(name)).strip(" .")[:40] or name


def _candidates(root: Path, files: list[Path], name: str, icon_name: str | None) -> tuple[list[Path], list[Path]]:
    """(icons, title pictures) by name, the likeliest first."""
    slug = _slug(name)
    icons, titles = [], []
    for path in files:
        if path.suffix.lower() not in PICTURE_EXT:
            continue
        relative = path.relative_to(root)
        if any(part.lower() in SKIPPED_FOLDERS for part in relative.parts[:-1]):
            continue
        stem = _plain(path.stem)
        bare = stem.rstrip("0123456789") or stem
        without = bare.removeprefix(slug) if slug else bare
        # gigalomania64 is larger than gigalomania48; 48x48/apps/game.png says it in the folder
        sizes = [int(number) for number in re.findall(r"\d{2,3}", relative.as_posix())]
        size = max((number for number in sizes if number <= 512), default=0)
        rank = None
        if icon_name and stem == _plain(icon_name):
            rank = 0
        elif (slug and bare == slug) or without in ("icon", "appicon", "gameicon"):
            rank = 1
        elif without == "logo":
            rank = 2
        if rank is not None:
            icons.append((rank, -size, path.suffix.lower() == ".ico", len(relative.parts), relative.as_posix(), path))
        if without in _TITLES:
            titles.append((_TITLES.index(without), len(relative.parts), relative.as_posix(), path))
    return [entry[-1] for entry in sorted(icons)], [entry[-1] for entry in sorted(titles)]


def _first(paths: list[Path], suits) -> tuple[Path | None, Picture | None]:
    for path in paths[:MAX_TRIES]:
        try:
            picture = read_picture(path)
        except ValueError:
            continue
        if suits(picture):
            return path, picture
    return None, None


def _is_icon(picture: Picture) -> bool:
    return min(picture.width, picture.height) >= 32 and 0.7 <= picture.width / picture.height <= 1.45


def _is_title(picture: Picture) -> bool:
    return picture.width >= 320 and picture.height >= 180 and 1.2 <= picture.width / picture.height <= 2.4


def add(root: Path, files: list[Path], name: str, folder: str = "vita-port") -> list[str]:
    """Make root/sce_sys ready to be packaged, and say what was used. Finished pictures already there are kept."""
    notes, own = [], root / OWN_DIR
    out, chosen = root / ART_DIR, {}
    for wanted in ("icon", "background"):
        path = own / f"{wanted}.png"
        if path.is_file():
            try:
                chosen[wanted] = (path, read_picture(path))
            except ValueError as exc:
                notes.append(f"{folder}/{OWN_DIR}/{wanted}.png was not used: {exc}.")
    icons, titles = _candidates(root, [path for path in files if own not in path.parents and out not in path.parents],
                                name, desktop_entry(root, files, name)[1])
    icon_path, icon = chosen.get("icon") or _first(icons, _is_icon)
    title_path, title = chosen.get("background") or _first(titles, _is_title)

    for path in sorted({out, *((out / relative).parent for relative in ART_FILES)}):
        if path.is_symlink():  # what is made here must not be written somewhere else
            path.unlink()
    kept = {}
    faults = {fault.split(":", 1)[0] for fault in livearea.check(out)["fails"]} if out.is_dir() else set()
    for relative in ART_FILES:
        path = out / relative
        if path.is_file() and not path.is_symlink():
            if relative in faults:
                notes.append(f"{ART_DIR}/{relative} was replaced, because a Vita would refuse to install it.")
            else:
                kept[relative] = path.read_bytes()
        elif path.is_symlink():
            path.unlink()
    make(out, name, icon, title)
    for relative, data in kept.items():
        (out / relative).write_bytes(data)

    if len(kept) == len(ART_FILES):
        made = f"the finished pictures in {ART_DIR} were used"
    else:
        used = [path.relative_to(root).as_posix() for path in (icon_path, title_path) if path]
        made = f"made from {' and '.join(used)}" if used else "a plain tile, as no icon was found in the source"
    notes.insert(0, f"Home screen: {made}. To use your own, put icon.png (square) or background.png (wide) in this "
                    f"project's {folder}/{OWN_DIR} folder and build again.")
    return notes
