"""Shrink and DXT-compress a folder of images into sheets, an index and a report.

The pictures are decoded and resized by Pillow and compressed by ispc_texcomp. Pillow then decodes the
result again, so the quality figures come from a different program than the one that compressed it.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
import struct
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import ispc_texcomp
from PIL import Image, ImageChops, ImageDraw, ImageStat

from .reasons import failure_reason
from .recipe import Recipe, Rule
from .sheets import MAX_SHEET, MIN_SHEET, Sheet, pack, power_of_two

INDEX_NAME = "images.tsv"
EXTENSIONS = {".png", ".jpg", ".jpeg", ".jpe", ".bmp", ".tga", ".gif", ".webp", ".avif"}
# Pillow goes by a file's contents, not its name, and would hand PostScript to an outside program.
FORMATS = ("PNG", "JPEG", "BMP", "TGA", "GIF", "WEBP", "AVIF")
# A small file can hold an enormous picture. Large ones are converted one at a time, last, to limit memory.
MAX_PICTURE = 8192 * 8192
LARGE_PICTURE = 8 * 1024 * 1024
BLOCK_BYTES = {"dxt1": 8, "dxt5": 16, "rgba8": 64}
# Compression spoils tiny pictures most and saves least on them, so "auto" leaves them alone.
SMALL_IMAGE_BYTES = 16 * 1024
PREVIEWS = 12
GREY = 48


class ConvertError(ValueError):
    """The conversion could not be started or finished."""


@dataclass(frozen=True)
class SourceFrame:
    number: int
    path: Path
    relative: str
    blend: str


@dataclass(frozen=True)
class SourceImage:
    name: str
    folder: str
    rule: Rule
    frames: tuple[SourceFrame, ...]


@dataclass(frozen=True)
class Frame:
    """One compressed frame. Sizes are in pixels, except the cell's, which are in blocks."""

    number: int
    width: int
    height: int
    original: tuple[int, int]
    margin: int
    cell: tuple[int, int]
    data: bytes


@dataclass
class Converted:
    source: SourceImage
    format: str
    alone: bool   # has its sheets to itself
    frames: list[Frame]
    psnr: float
    digests: list[tuple[str, str]]
    original_bytes: int
    notes: list[str]
    pictures: tuple[Image.Image, Image.Image] | None = None


# Finding images

def find_images(root: Path, recipe: Recipe) -> tuple[list[SourceImage], list[str], list[str]]:
    """Group the files under `root` into images. Also returns the excluded files and any problems."""
    frames: dict[str, dict[int, SourceFrame]] = defaultdict(dict)
    keep, excluded, problems = set(), [], []
    for folder, folders, files in os.walk(root):
        folders.sort()
        for file in sorted(files):
            path = Path(folder, file)
            if path.suffix.lower() not in EXTENSIONS or path.is_symlink():
                continue
            relative = path.relative_to(root).as_posix()
            if recipe.excluded(relative):
                excluded.append(relative)
                continue
            parsed = recipe.parse(relative[:-len(path.suffix)])
            if re.search(r"[\x00-\x1f\ud800-\udfff]", relative):   # surrogates stand for undecodable bytes
                problems.append(f"{ascii(relative)}: the name is not valid text, so it was left out.")
                continue
            if parsed.keep:
                keep.add(parsed.name)
            taken = frames[parsed.name].get(parsed.frame)
            if taken:
                problems.append(f"{relative}: same image and frame number as {taken.relative}, so it was left out.")
                continue
            frames[parsed.name][parsed.frame] = SourceFrame(parsed.frame, path, relative, parsed.blend)
    images = []
    for name, numbered in sorted(frames.items()):
        ordered = tuple(numbered[number] for number in sorted(numbered))
        if [frame.number for frame in ordered] != list(range(len(ordered))):
            problems.append(f"{name}: frame numbers do not run 0, 1, 2…; they were kept as they are.")
        rule = recipe.rule_for(ordered[0].relative)
        if name in keep:
            rule = Rule(rule.match, 1.0, rule.format, rule.pack, rule.load)
        folder = name.split("/")[0] if "/" in name else "images"
        images.append(SourceImage(name, folder, rule, ordered))
    return images, excluded, problems


# Pixels

def _rgba(image: Image.Image) -> Image.Image:
    image.load()
    if image.mode.startswith("I"):   # 16-bit grey, which Pillow would clip instead of scaling
        image = image.convert("I").point(lambda value: value * (1 / 257) + 0.5).convert("L")
    return image.convert("RGBA")


def _load(data: bytes, scale: float, limit: int, blend: str,
          premultiplied: bool) -> tuple[Image.Image, tuple[int, int], bool]:
    """Decode and shrink one file. Returns the picture, its original size and whether the file holds several."""
    with Image.open(io.BytesIO(data), formats=FORMATS) as image:
        original = image.size
        several = getattr(image, "n_frames", 1) > 1
        scale = min(scale, limit / max(original))
        size = tuple(min(limit, max(1, math.ceil(side * scale))) for side in original)
        return _shrink(_rgba(image), size, blend, premultiplied), original, several


def _shrink(image: Image.Image, size: tuple[int, int], blend: str, premultiplied: bool) -> Image.Image:
    """Resize without letting see-through pixels tint their neighbours, and apply the blend."""
    if not premultiplied:
        if size != image.size:
            image = image.resize(size, Image.Resampling.BOX)
        return _fill_clear_pixels(image)
    # From here "RGBA" holds colours already multiplied by alpha; Pillow calls that mode "RGBa".
    ready = image if blend == "premultiplied" else _relabel(image.convert("RGBa"), "RGBA")
    if size != ready.size:
        ready = _relabel(_relabel(ready, "RGBa").resize(size, Image.Resampling.BOX), "RGBA")
    if blend == "additive":
        ready.putalpha(0)
    elif blend == "half-additive":
        ready.putalpha(ready.getchannel("A").point(lambda alpha: alpha >> 2))
    return ready


def _relabel(image: Image.Image, mode: str) -> Image.Image:
    return Image.frombytes(mode, image.size, image.tobytes())


def _fill_clear_pixels(image: Image.Image) -> Image.Image:
    """Give invisible pixels their neighbours' colour, so smooth scaling shows no dark outline."""
    alpha = image.getchannel("A")
    if alpha.getextrema()[0] > 0:
        return image
    small = (max(1, image.width // 4), max(1, image.height // 4))
    around = image.convert("RGBa").resize(small, Image.Resampling.BOX)
    around = around.resize(image.size, Image.Resampling.BILINEAR).convert("RGBA")
    filled = Image.composite(image, around, alpha.point(lambda value: 255 if value else 0))
    filled.putalpha(alpha)
    return filled


def _blocks(pixels: int) -> int:
    return (pixels + 3) // 4


def _cell_side(pixels: int, bare: bool) -> int:
    """Blocks needed along one side, with room for a copy of the edge pixels where smooth scaling reads them."""
    if not bare:
        return _blocks(pixels + 2)
    fills_sheet = pixels == max(power_of_two(pixels), MIN_SHEET * 4)
    return _blocks(pixels if fills_sheet else pixels + 1)


def _with_edges(image: Image.Image, margin: int, cell: tuple[int, int]) -> Image.Image:
    """Put the image in its cell and repeat its outer pixels into the space around it."""
    width, height = image.size
    full_width, full_height = cell[0] * 4, cell[1] * 4
    if (full_width, full_height) == image.size:
        return image
    canvas = Image.new("RGBA", (full_width, full_height))
    canvas.paste(image, (margin, margin))
    right, bottom = margin + width, margin + height

    def repeat(source: tuple[int, int, int, int], target: tuple[int, int, int, int]) -> None:
        size = (target[2] - target[0], target[3] - target[1])
        if min(size) > 0:
            canvas.paste(canvas.crop(source).resize(size, Image.Resampling.NEAREST), target[:2])

    repeat((margin, margin, margin + 1, bottom), (0, margin, margin, bottom))
    repeat((right - 1, margin, right, bottom), (right, margin, full_width, bottom))
    repeat((0, margin, full_width, margin + 1), (0, 0, full_width, margin))
    repeat((0, bottom - 1, full_width, bottom), (0, bottom, full_width, full_height))
    return canvas


def compress(image: Image.Image, kind: str) -> bytes:
    raw = image.tobytes()
    if kind == "rgba8":
        return raw
    surface = ispc_texcomp.RGBASurface(raw, image.width, image.height, image.width * 4)
    encode = ispc_texcomp.compress_blocks_bc1 if kind == "dxt1" else ispc_texcomp.compress_blocks_bc3
    return bytes(encode(surface))


def decompress(data: bytes, size: tuple[int, int], kind: str) -> Image.Image:
    if kind == "rgba8":
        return Image.frombytes("RGBA", size, data)
    return Image.frombytes("RGBA", size, data, "bcn", (1, "DXT1") if kind == "dxt1" else (3, "DXT5"))


def _error(before: Image.Image, after: Image.Image, opaque: bool) -> tuple[float, int]:
    """Total squared error per channel and pixel count. Blank areas would flatter the score, so only
    pixels that show something count, and those in the same 4x4 tile as one."""
    bands = before.split()
    visible = bands[0]
    for band in bands[1:]:
        visible = ImageChops.lighter(visible, band)
    difference = ImageChops.difference(before, after)
    if opaque:
        difference = difference.convert("RGB")
    tiles = visible.point(lambda value: 255 if value else 0).reduce(4).point(lambda value: 255 if value else 0)
    near = tiles.resize((tiles.width * 4, tiles.height * 4), Image.Resampling.NEAREST).crop((0, 0, *before.size))
    stat = ImageStat.Stat(difference, near)
    return sum(stat.sum2) / len(stat.sum2), stat.count[0]


def _psnr(squared: float, pixels: int) -> float:
    return 99.0 if not pixels or not squared else min(99.0, 10 * math.log10(255 * 255 * pixels / squared))


def _most_pixels(source: SourceImage) -> int:
    """The size of the image's largest frame, read from the file headers alone."""
    most = 0
    for frame in source.frames:
        with Image.open(frame.path, formats=FORMATS) as image:
            pixels = image.width * image.height
            if pixels > MAX_PICTURE:
                raise ConvertError(f"the picture is too large to convert ({image.width}x{image.height}).")
            most = max(most, pixels)
    return most


def convert_image(source: SourceImage, recipe: Recipe, keep_pictures: bool = False) -> Converted:
    premultiplied = recipe.alpha == "premultiplied"
    pictures, digests, notes, original_bytes = [], [], [], 0
    for frame in source.frames:
        data = frame.path.read_bytes()
        digests.append((frame.relative, hashlib.sha256(data).hexdigest()))
        limit = MAX_SHEET * 4 - (0 if len(source.frames) == 1 else 2)
        picture, original, several = _load(data, source.rule.scale, limit, frame.blend, premultiplied)
        if several:
            notes.append(f"{frame.relative}: the file is an animation; only its first picture was used.")
        original_bytes += original[0] * original[1] * 4
        if limit / max(original) < source.rule.scale:
            notes.append(f"{frame.relative}: shrunk to fit the Vita's 4096-pixel limit.")
        pictures.append((frame, original, picture))
    if len({original for _, original, _ in pictures}) > 1:
        notes.append(f"{source.name}: its frames are not all the same size.")

    opaque = all(picture.getchannel("A").getextrema()[0] == 255 for _, _, picture in pictures)
    kind = source.rule.format
    if kind == "auto":
        small = sum(picture.width * picture.height * 4 for _, _, picture in pictures) <= SMALL_IMAGE_BYTES
        kind = "rgba8" if small else "dxt1" if opaque else "dxt5"
    elif kind == "dxt1" and not opaque:
        kind = "dxt5"
        notes.append(f"{source.name}: has see-through parts, so it was stored as dxt5 instead of dxt1.")

    # A single picture too big for a shared sheet gets its own, and then needs no space around it.
    alone = source.rule.pack == "own" or (
        len(pictures) == 1 and max(pictures[0][2].size) + 2 > recipe.sheet)
    bare = alone and len(pictures) == 1
    frames, squared, pixels, shown = [], 0.0, 0, None
    margin = 0 if bare else 1
    for frame, original, picture in pictures:
        cell = (_cell_side(picture.width, bare), _cell_side(picture.height, bare))
        canvas = _with_edges(picture, margin, cell)
        data = compress(canvas, kind)
        back = decompress(data, canvas.size, kind).crop(
            (margin, margin, margin + picture.width, margin + picture.height))
        wrong, count = _error(picture, back, opaque)
        squared, pixels = squared + wrong, pixels + count
        if keep_pictures and shown is None:
            shown = (picture, back)
        frames.append(Frame(frame.number, *picture.size, original, margin, cell, data))
    return Converted(source, kind, alone, frames, _psnr(squared, pixels), digests, original_bytes, notes, shown)


# Files

def dds_header(width: int, height: int, kind: str) -> bytes:
    """A plain single-picture DDS header (128 bytes); the pixels or blocks follow, top row first."""
    size = _blocks(width) * _blocks(height) * BLOCK_BYTES[kind]
    if kind == "rgba8":
        flags, pitch = 0x100F, width * 4
        pixel = struct.pack("<II4sIIIII", 32, 0x41, b"\0" * 4, 32, 0xFF, 0xFF00, 0xFF0000, 0xFF000000)
    else:
        flags, pitch = 0x81007, size
        pixel = struct.pack("<II4sIIIII", 32, 0x4, kind.upper().encode(), 0, 0, 0, 0, 0)
    head = struct.pack("<4sIIIIIII44x", b"DDS ", 124, flags, height, width, pitch, 0, 0)
    return head + pixel + struct.pack("<IIIII", 0x1000, 0, 0, 0, 0)


def sheet_bytes(sheet: Sheet, frames: dict, kind: str) -> bytes:
    """Copy each compressed cell into place. Whole blocks move, so nothing is compressed twice."""
    # Uncompressed pixels are stored in rows of pixels, compressed ones in rows of 4x4 blocks.
    rows_per_block, unit = (4, 16) if kind == "rgba8" else (1, BLOCK_BYTES[kind])
    stride = sheet.width * unit
    out = bytearray(stride * sheet.height * rows_per_block)
    for key, (x, y) in sheet.placed.items():
        frame = frames[key]
        length = frame.cell[0] * unit
        for row in range(frame.cell[1] * rows_per_block):
            start = (y * rows_per_block + row) * stride + x * unit
            out[start:start + length] = frame.data[row * length:(row + 1) * length]
    return dds_header(sheet.width * 4, sheet.height * 4, kind) + out


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "images"


def _on_grey(image: Image.Image, premultiplied: bool) -> Image.Image:
    if not premultiplied:
        return Image.alpha_composite(Image.new("RGBA", image.size, (GREY, GREY, GREY, 255)), image).convert("RGB")
    behind = image.getchannel("A").point(lambda alpha: (255 - alpha) * GREY // 255)
    return ImageChops.add(image.convert("RGB"), Image.merge("RGB", (behind,) * 3))


def _preview(results: list[Converted], recipe: Recipe) -> Image.Image:
    """The images that lost most, before and after compression, side by side and enlarged where small."""
    side, text = 256, 16
    page = Image.new("RGB", (4 * (side + 8) + 8, math.ceil(len(results) / 2) * (side + text + 12) + 8), (24, 24, 24))
    draw = ImageDraw.Draw(page)
    for number, result in enumerate(results):
        pictures = convert_image(result.source, recipe, keep_pictures=True).pictures
        left, top = 8 + number % 2 * 2 * (side + 8), 8 + number // 2 * (side + text + 12)
        label = result.source.name.encode("ascii", "replace").decode()[-60:]
        draw.text((left, top), f"{label}  {result.psnr:.1f} dB  (before | after)", (230, 230, 230))
        for place, picture in enumerate(pictures):
            x, y = max(0, (picture.width - side) // 2), max(0, (picture.height - side) // 2)
            part = _on_grey(picture.crop((x, y, min(picture.width, x + side), min(picture.height, y + side))),
                            recipe.alpha == "premultiplied")
            zoom = max(1, side // max(part.size))
            part = part.resize((part.width * zoom, part.height * zoom), Image.Resampling.NEAREST)
            page.paste(part, (left + place * (side + 8), top + text))
    return page


def _mib(size: int) -> str:
    return f"{size / 1048576:.1f} MiB"


def summary(report: dict) -> str:
    lines = [f"Images converted with the \"{report['recipe']['name']}\" recipe", ""]
    lines.append(f"{'Folder':<14}{'Loaded':<11}{'Images':>7}{'Frames':>8}{'Before':>12}{'On the Vita':>13}{'Quality':>10}")
    for row in report["groups"]:
        lines.append(f"{row['folder'][:13]:<14}{'at start' if row['load'] == 'start' else 'on demand':<11}{row['images']:>7}"
                     f"{row['frames']:>8}{_mib(row['before_bytes']):>12}{_mib(row['vita_bytes']):>13}"
                     f"{row['median_psnr']:>7.1f} dB")
    totals = report["totals"]
    lines += ["", f"Loaded at start: {_mib(totals['start']['before_bytes'])} before, "
                  f"{_mib(totals['start']['vita_bytes'])} on the Vita."]
    if totals["demand"]["vita_bytes"]:
        lines.append(f"Loaded on demand, if all at once: {_mib(totals['demand']['before_bytes'])} before, "
                     f"{_mib(totals['demand']['vita_bytes'])} on the Vita. "
                     f"The largest single image takes {_mib(totals['demand']['largest_bytes'])}.")
    lines += ["", "Quality is each folder's middle score against the resized image; higher is better. "
                  "It does not count detail lost by shrinking.",
              "Look at preview.png, which shows the images that scored worst. None of this was checked on a Vita."]
    for title, entries in (("Could not be converted", report["failed"]), ("Worth knowing", report["notes"])):
        if entries:
            lines += ["", f"{title} ({len(entries)}):", *(f"- {entry}" for entry in entries)]
    return "\n".join(lines) + "\n"


def convert_folder(root: Path, output: Path, recipe: Recipe, progress=lambda done, total: None) -> dict:
    """Convert every image under `root` into the new folder `output`. Nothing appears there unless it finishes."""
    root, output = Path(root).resolve(), Path(output).resolve()
    if not root.is_dir():
        raise ConvertError("The images folder does not exist.")
    if output.is_relative_to(root):
        raise ConvertError("Choose an output folder outside the game's images.")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ConvertError("The output folder must be new or empty.")
    images, excluded, notes = find_images(root, recipe)
    if not images:
        raise ConvertError("No images were found in that folder.")

    results, failed = [], []

    def attempt(source: SourceImage, large: bool = False) -> Converted | str | None:
        """The converted image, or what went wrong, or None for one that is too large to do now."""
        try:
            if not large and _most_pixels(source) > LARGE_PICTURE:
                return None
            return convert_image(source, recipe)
        except Exception as exc:   # decoders raise many kinds for damaged files; one must not end the run
            return f"{source.name}: {failure_reason(exc)}"

    outcomes, done = [], 0
    pool = ThreadPoolExecutor(max_workers=os.cpu_count() or 1)
    try:
        for outcome in pool.map(attempt, images):
            outcomes.append(outcome)
            if outcome is not None:
                done += 1
                progress(done, len(images))
    finally:
        pool.shutdown(cancel_futures=True)
    for number, source in enumerate(images):
        if outcomes[number] is None:
            outcomes[number] = attempt(source, large=True)
            done += 1
            progress(done, len(images))
    for outcome in outcomes:
        if isinstance(outcome, str):
            failed.append(outcome)
        else:
            results.append(outcome)
            notes += outcome.notes
    if not results:
        raise ConvertError("None of the images could be read. " + failed[0])

    output.parent.mkdir(parents=True, exist_ok=True)
    # Not tempfile, whose folders are private: the output would stay that way when it is moved into place.
    work = output.parent / f".vitaforge-images-{uuid.uuid4().hex}"
    work.mkdir()
    try:
        report = _write(work, results, recipe, notes, failed, excluded)
        if output.exists():
            output.rmdir()
        work.rename(output)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return report


def _write(work: Path, results: list[Converted], recipe: Recipe, notes: list[str], failed: list[str],
           excluded: list[str]) -> dict:
    groups: dict[tuple, list[int]] = defaultdict(list)
    for number, result in enumerate(results):
        source = result.source
        groups[(source.folder, source.rule.load, result.format, number if result.alone else -1)].append(number)

    (work / "sheets").mkdir()
    frames = {(number, position): frame for number, result in enumerate(results)
              for position, frame in enumerate(result.frames)}
    counters: dict[str, int] = defaultdict(int)
    records, where = [], {}
    memory: dict[tuple[str, str], int] = defaultdict(int)
    largest: dict[int, int] = defaultdict(int)
    for (folder, load, kind, own), members in sorted(groups.items()):
        sheets, split = pack([[((number, position), *frame.cell)
                               for position, frame in enumerate(results[number].frames)] for number in members],
                             recipe.sheet // 4)
        notes += [f"{results[members[place]].source.name}: its frames needed more than one sheet." for place in split]
        for sheet in sheets:
            slug = _slug(folder)
            name = f"sheets/{slug}-{counters[slug]:04}.dds"
            counters[slug] += 1
            data = sheet_bytes(sheet, frames, kind)
            (work / name).write_bytes(data)
            for key, spot in sheet.placed.items():
                where[key] = (len(records), spot)
            size = len(data) - 128
            memory[(folder, load)] += size
            if own >= 0:
                largest[own] += size
            records.append({"file": name, "width": sheet.width * 4, "height": sheet.height * 4, "format": kind,
                            "bytes": size, "used": round(sheet.used / (sheet.width * sheet.height), 3),
                            "load": load, "sha256": hashlib.sha256(data).hexdigest()})

    lines = ["vitaforge-images\t1\t" + recipe.alpha]
    lines += [f"sheet\t{number}\t{record['file']}\t{record['width']}\t{record['height']}\t{record['format']}"
              for number, record in enumerate(records)]
    for key, frame in frames.items():
        number, (x, y) = where[key]
        lines.append("\t".join(map(str, (
            "image", results[key[0]].source.name, frame.number, number, x * 4 + frame.margin, y * 4 + frame.margin,
            frame.width, frame.height, *frame.original))))
    (work / INDEX_NAME).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    rows: dict[tuple[str, str], list[Converted]] = defaultdict(list)
    for result in results:
        rows[(result.source.folder, result.source.rule.load)].append(result)
    source_digest = hashlib.sha256()
    for relative, digest in sorted(entry for result in results for entry in result.digests):
        source_digest.update(f"{digest}  {relative}\n".encode())

    def total(load: str) -> dict:
        return {"before_bytes": sum(r.original_bytes for r in results if r.source.rule.load == load),
                "vita_bytes": sum(size for key, size in memory.items() if key[1] == load),
                "largest_bytes": max((size for number, size in largest.items()
                                      if results[number].source.rule.load == load), default=0)}

    report = {
        "schema": 1,
        "recipe": {"name": recipe.name, "alpha": recipe.alpha, "sheet": recipe.sheet, "pattern": recipe.pattern.pattern,
                   "blend": recipe.blend, "exclude": recipe.exclude, "rules": [vars(rule) for rule in recipe.rules]},
        "tools": {"pillow": version("pillow"), "ispc_texcomp": version("ispc_texcomp")},
        "source_sha256": source_digest.hexdigest(),
        "index_sha256": hashlib.sha256((work / INDEX_NAME).read_bytes()).hexdigest(),
        "totals": {"start": total("start"), "demand": total("demand")},
        "groups": [{"folder": folder, "load": load, "images": len(members),
                    "frames": sum(len(r.frames) for r in members),
                    "before_bytes": sum(r.original_bytes for r in members), "vita_bytes": memory[(folder, load)],
                    "median_psnr": round(sorted(r.psnr for r in members)[len(members) // 2], 1)}
                   for (folder, load), members in sorted(rows.items(), key=lambda row: (row[0][1] != "start", row[0]))],
        "failed": failed, "notes": sorted(notes), "excluded": excluded, "sheets": records,
        "images": [{"name": r.source.name, "format": r.format, "psnr": round(r.psnr, 1)} for r in results],
    }
    _preview(sorted(results, key=lambda r: (r.psnr, r.source.name))[:PREVIEWS], recipe).save(work / "preview.png")
    (work / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (work / "report.txt").write_text(summary(report), encoding="utf-8")
    return report
