"""Home screen pictures: reading the game's own, and writing only what a Vita accepts."""
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from vitaforge.core import home_art
from vita_porter import livearea
from vita_porter.images import png_info, write_png


def png(path: Path, width: int, height: int, pixel: tuple) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_png(path, width, height, bytes(pixel) * (width * height), color_type={1: 0, 3: 2, 4: 6}[len(pixel)])
    return path


def bmp(width: int, height: int, depth: int, rows: bytes, palette: bytes = b"", tall: int = 1) -> bytes:
    return struct.pack("<IiiHHIIiiII", 40, width, height * tall, 1, depth, 0, 0, 0, 0, len(palette) // 4, 0) + palette + rows


class HomeArtTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "game"
        self.root.mkdir()

    def add(self, name="My Game"):
        files = sorted(p for p in self.root.rglob("*") if p.is_file())
        notes = home_art.add(self.root, files, name)
        self.assertEqual(livearea.check(self.root / "sce_sys")["fails"], [])
        return notes

    def colour(self, name, x, y):
        picture = home_art.read_picture(self.root / "sce_sys" / name)
        at = (y * picture.width + x) * 4
        return tuple(picture.pixels[at:at + 3])

    def test_a_game_without_pictures_gets_a_plain_tile(self):
        self.assertIn("a plain tile", self.add()[0])
        first = {p.name: p.read_bytes() for p in (self.root / "sce_sys").rglob("*.png")}
        for path in (self.root / "sce_sys").rglob("*.png"):
            path.unlink()
        self.add()
        self.assertEqual(first, {p.name: p.read_bytes() for p in (self.root / "sce_sys").rglob("*.png")}, "same every time")

    def test_the_games_icon_and_title_are_used(self):
        png(self.root / "mygame32.png", 32, 32, (0, 0, 255))
        png(self.root / "mygame64.png", 64, 64, (255, 0, 0))
        png(self.root / "gfx/title.png", 640, 400, (0, 200, 0))
        png(self.root / "tests/icon.png", 64, 64, (9, 9, 9))
        self.assertIn("mygame64.png and gfx/title.png", self.add("mygame-1.0")[0])
        self.assertEqual(self.colour("icon0.png", 64, 64), (255, 0, 0))
        self.assertEqual(self.colour("pic0.png", 5, 5), (0, 200, 0))

    def test_the_persons_own_pictures_win_and_a_broken_one_is_reported(self):
        png(self.root / "icon.png", 64, 64, (255, 0, 0))
        png(self.root / "home-screen/icon.png", 200, 200, (1, 2, 3, 255))
        (self.root / "home-screen/background.png").write_bytes(b"not a picture at all")
        notes = self.add()
        self.assertEqual(self.colour("icon0.png", 64, 64), (1, 2, 3))
        self.assertIn("background.png was not used", notes[1])

    def test_finished_pictures_are_kept_and_unusable_ones_replaced(self):
        self.add()
        kept = self.root / "sce_sys/livearea/contents/bg0.png"
        write_png(kept, 840, 500, bytes(840 * 500), color_type=3, palette=bytes((7, 8, 9)) * 256)
        png(self.root / "sce_sys/icon0.png", 512, 512, (1, 1, 1))
        notes = self.add()
        self.assertEqual(self.colour("livearea/contents/bg0.png", 1, 1), (7, 8, 9))
        self.assertEqual(png_info(self.root / "sce_sys/icon0.png")["width"], 128)
        self.assertIn("icon0.png was replaced", " ".join(notes))

    @unittest.skipIf(os.name == "nt", "links need extra rights on Windows")
    def test_a_linked_picture_folder_is_not_followed(self):
        with tempfile.TemporaryDirectory() as elsewhere:
            (self.root / "sce_sys").symlink_to(elsewhere, target_is_directory=True)
            self.add()
            self.assertEqual(list(Path(elsewhere).iterdir()), [])
        self.assertTrue((self.root / "sce_sys" / "icon0.png").is_file())

    def test_a_picture_with_many_colours_is_kept_close(self):
        width, height = 320, 200
        pixels = b"".join(bytes((x * 255 // 319, y * 255 // 199, 90)) for y in range(height) for x in range(width))
        write_png(self.root / "title.png", width, height, pixels)
        self.add()
        red, green, _ = self.colour("pic0.png", 720, 408)
        self.assertLess(abs(red - 191), 16)
        self.assertLess(abs(green - 191), 16)

    def test_windows_icons_and_bitmaps(self):
        rows = bytes((10, 20, 30, 0)) * (32 * 32)  # blue, green, red; no alpha, so the mask counts
        mask = (b"\xff\xff\0\0" * 32)
        body = bmp(32, 32, 32, rows + mask, tall=2)
        icon = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 32, 32, 0, 0, 1, 32, len(body), 22) + body
        picture = home_art.read_ico(icon)
        self.assertEqual((picture.width, picture.height), (32, 32))
        self.assertEqual(bytes(picture.pixels[:4]), bytes((30, 20, 10, 0)))
        self.assertEqual(bytes(picture.pixels[31 * 4:32 * 4]), bytes((30, 20, 10, 255)))
        body = bmp(3, 2, 8, bytes((0, 1, 1, 0, 1, 1, 1, 0)), bytes((1, 2, 3, 0, 4, 5, 6, 0)))
        picture = home_art.read_bmp(b"BM" + struct.pack("<IHHI", 0, 0, 0, 14 + 40 + 8) + body)
        self.assertEqual(bytes(picture.pixels[:4]), bytes((6, 5, 4, 255)), "the last row is stored first")
        self.assertEqual(bytes(picture.pixels[12:16]), bytes((3, 2, 1, 255)))

    def test_hostile_pictures_are_refused_quickly(self):
        def chunk(kind, body):
            return struct.pack(">I", len(body)) + kind + body + bytes(4)
        head = lambda w, h, depth=8, colour=2: home_art.PNG_SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, colour, 0, 0, 0))
        bomb = zlib.compress(bytes(50_000_000))
        for data in (b"", b"BM", home_art.PNG_SIG, head(60000, 60000) + chunk(b"IDAT", bomb), head(4, 4) + chunk(b"IDAT", b"x"),
                     head(4, 4) + chunk(b"IDAT", zlib.compress(b"\x09" * 52)), head(4, 4, 8, 3) + chunk(b"IDAT", bomb),
                     head(0, 4), head(4, 4, 3), b"\0\0\1\0\1\0", b"\0\0\1\0\1\0" + b"\xff" * 16,
                     b"BM" + bytes(12) + bmp(-5, 5, 24, b""), b"BM" + bytes(12) + bmp(5, 5, 24, b"")):
            path = self.root / "icon.png"
            path.write_bytes(data)
            with self.assertRaises(ValueError):
                home_art.read_picture(path)
            home_art.read_picture(png(self.root / "ok.png", 4, 4, (1, 1, 1)))
        self.assertIn("a plain tile", self.add()[0])


if __name__ == "__main__":
    unittest.main()
