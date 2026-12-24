"""Lay rectangles out on power-of-two sheets.

The Vita stores a compressed texture in a power-of-two area whatever its real size (vitaGL's
gpu_alloc_compressed_texture rounds both sides up), so any other sheet size only wastes memory.
Everything here is measured in 4x4 pixel blocks, the unit DXT compresses.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MAX_SHEET = 4096 // 4   # vitaGL's GXM_TEX_MAX_SIZE
MIN_SHEET = 8 // 4

Key = tuple[int, int]             # (image number, frame number)
Cell = tuple[Key, int, int]       # key, width, height


def power_of_two(value: int) -> int:
    return 1 << max(0, value - 1).bit_length()


@dataclass
class Sheet:
    width: int
    height: int
    placed: dict[Key, tuple[int, int]] = field(default_factory=dict)
    skyline: list[tuple[int, int, int]] = field(default_factory=list)   # x, y, width: left to right
    used: int = 0

    def __post_init__(self):
        if not self.skyline:
            self.skyline = [(0, 0, self.width)]

    def _find(self, width: int, height: int) -> tuple[int, int] | None:
        best = None
        for start, (x, _, _) in enumerate(self.skyline):
            if x + width > self.width:
                break
            y, left = 0, width
            for _, top, span in self.skyline[start:]:
                y = max(y, top)
                left -= span
                if left <= 0:
                    break
            if y + height <= self.height and (best is None or (y, x) < best):
                best = (y, x)
        return (best[1], best[0]) if best else None

    def _raise(self, x: int, width: int, top: int) -> None:
        line = []
        for left, y, span in self.skyline:
            right = left + span
            if left < x:
                line.append((left, y, min(right, x) - left))
            if right > x + width:
                begin = max(left, x + width)
                line.append((begin, y, right - begin))
        line.append((x, top, width))
        merged: list[tuple[int, int, int]] = []
        for part in sorted(line):
            if merged and merged[-1][1] == part[1]:
                last = merged.pop()
                part = (last[0], last[1], last[2] + part[2])
            merged.append(part)
        self.skyline = merged

    def add(self, cells: list[Cell]) -> bool:
        """Place every cell, or change nothing and return False."""
        area = sum(width * height for _, width, height in cells)
        if self.used + area > self.width * self.height:
            return False
        before = self.skyline
        spots = {}
        for key, width, height in cells:
            spot = self._find(width, height)
            if spot is None:
                self.skyline = before
                return False
            spots[key] = spot
            self._raise(spot[0], width, spot[1] + height)
        self.placed.update(spots)
        self.used += area
        return True


def _tallest_first(cells: list[Cell]) -> list[Cell]:
    return sorted(cells, key=lambda cell: (-cell[2], -cell[1], cell[0]))


def _smallest(cells: list[Cell], current: Sheet) -> Sheet:
    """The same cells on the smallest power-of-two sheet that holds them."""
    widest = max(cell[1] for cell in cells)
    tallest = max(cell[2] for cell in cells)
    sizes = [2 ** n for n in range(MIN_SHEET.bit_length() - 1, MAX_SHEET.bit_length())]
    options = sorted(
        (width * height, max(width, height), width, height) for width in sizes for height in sizes
        if width >= widest and height >= tallest and current.used <= width * height < current.width * current.height
    )
    for _, _, width, height in options:
        sheet = Sheet(width, height)
        if sheet.add(_tallest_first(cells)):
            return sheet
    return current


def pack(images: list[list[Cell]], limit: int) -> tuple[list[Sheet], list[int]]:
    """Pack each image's cells, keeping one image's frames on one sheet wherever they fit.

    Sheets are at most `limit` blocks a side unless an image needs a larger one. Returns the sheets,
    and the positions in `images` of those whose frames had to be split over several sheets.
    """
    sheets: list[Sheet] = []
    split = []
    order = sorted(range(len(images)), key=lambda n: (
        -max(cell[2] for cell in images[n]), -sum(cell[1] * cell[2] for cell in images[n]), n))
    for number in order:
        cells = _tallest_first(images[number])
        if any(sheet.add(cells) for sheet in sheets):
            continue
        for size in dict.fromkeys((limit, MAX_SHEET)):
            sheet = Sheet(size, size)
            if sheet.add(cells):
                sheets.append(sheet)
                break
        else:
            split.append(number)
            sheet = None
            for cell in sorted(images[number]):
                if sheet is None or not sheet.add([cell]):
                    sheet = Sheet(MAX_SHEET, MAX_SHEET)
                    if not sheet.add([cell]):
                        raise ValueError("An image is larger than the largest sheet.")
                    sheets.append(sheet)
    sizes = {cell[0]: cell for cells in images for cell in cells}
    return [_smallest([sizes[key] for key in sheet.placed], sheet) for sheet in sheets], sorted(split)
