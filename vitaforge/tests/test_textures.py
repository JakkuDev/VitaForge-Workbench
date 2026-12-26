"""The image converter: recipes, sheet layout and the converted files. All pictures are made here."""
import contextlib
import csv
import importlib.util
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from vitaforge import forge
from vitaforge.tests.helpers import icacls, permissions
from vitaforge.textures import sheets
from vitaforge.textures.recipe import RecipeError, bundled, load_recipe, parse_recipe

READY = all(importlib.util.find_spec(name) for name in ("PIL", "ispc_texcomp"))
if READY:
    from PIL import Image
    from vitaforge.textures import convert


class RecipeTests(unittest.TestCase):
    def test_bundled_recipes_load(self):
        self.assertEqual(bundled(), ["endless-sky", "plain"])
        for name in bundled():
            load_recipe(name)

    def test_endless_sky_names(self):
        parse = load_recipe("endless-sky").parse
        for stem, name, frame, blend, keep in (
            ("ship/hawk", "ship/hawk", 0, "alpha", False),
            ("effect/spark+03", "effect/spark", 3, "additive", False),
            ("effect/a-1^12", "effect/a-1", 12, "half-additive", False),
            ("_menu/haze-67+", "_menu/haze-67", 0, "additive", False),
            ("ship/x=2", "ship/x", 2, "premultiplied", False),
            ("ship/hawk-1@sw", "ship/hawk@sw", 1, "alpha", False),
            ("ui/key@1x", "ui/key", 0, "alpha", True),
            ("ship/mk 2", "ship/mk 2", 0, "alpha", False),
        ):
            with self.subTest(stem):
                parsed = parse(stem)
                self.assertEqual((parsed.name, parsed.frame, parsed.blend, parsed.keep), (name, frame, blend, keep))

    def test_first_matching_rule_wins_and_star_crosses_folders(self):
        recipe = load_recipe("endless-sky")
        self.assertEqual(recipe.rule_for("ship/deep/er/hawk.png").scale, 0.5)
        self.assertEqual(recipe.rule_for("star/smoke ring-0.png").scale, 0.25)
        self.assertEqual(recipe.rule_for("ui/key.png").scale, 1.0)
        self.assertTrue(recipe.excluded("font/ubuntu14r.png"))

    def test_mistakes_are_refused(self):
        for text in ("colour = 1", "sheet = 1000", 'pattern = "(.+)"', 'pattern = "("', 'exclude = "x"',
                     "[[rule]]\nscale = 2", "[[rule]]\nscale = true", '[[rule]]\nformat = "png"', "[[rule]]\nshrink = 1",
                     '[blend]\n"+" = "additive"', "not toml"):
            with self.subTest(text), self.assertRaises(RecipeError):
                parse_recipe(text)
        with self.assertRaises(RecipeError):
            load_recipe("no-such-recipe")


class SheetTests(unittest.TestCase):
    def check(self, images, packed):
        cells = {cell[0]: cell for cells in images for cell in cells}
        self.assertEqual(sorted(cells), sorted(key for sheet in packed for key in sheet.placed))
        for sheet in packed:
            self.assertEqual((sheet.width & (sheet.width - 1), sheet.height & (sheet.height - 1)), (0, 0))
            taken = set()
            for key, (x, y) in sheet.placed.items():
                _, width, height = cells[key]
                self.assertTrue(x + width <= sheet.width and y + height <= sheet.height)
                area = {(left, top) for left in range(x, x + width) for top in range(y, y + height)}
                self.assertFalse(area & taken)
                taken |= area

    def test_random_cells_never_overlap_and_frames_stay_together(self):
        rng = random.Random(4)
        images = [[((n, f), *size) for f in range(rng.randint(1, 9))]
                  for n, size in enumerate((rng.randint(1, 20), rng.randint(1, 20)) for _ in range(80))]
        packed, split = sheets.pack(images, 64)
        self.check(images, packed)
        self.assertEqual(split, [])
        for number in range(len(images)):
            self.assertEqual(sum(any(key[0] == number for key in sheet.placed) for sheet in packed), 1)

    def test_sheet_is_as_small_as_its_contents_allow(self):
        packed, _ = sheets.pack([[((0, 0), 64, 32)]], 512)
        self.assertEqual([(sheet.width, sheet.height) for sheet in packed], [(64, 32)])

    def test_large_image_gets_a_larger_sheet_and_too_many_frames_are_split(self):
        packed, split = sheets.pack([[((0, 0), 600, 10)]], 512)
        self.assertEqual((packed[0].width, split), (1024, []))
        images = [[((0, frame), 600, 600) for frame in range(3)]]
        packed, split = sheets.pack(images, 512)
        self.assertEqual((len(packed), split), (3, [0]))


class CommandTests(unittest.TestCase):
    def run_images(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = forge.main(["images", *map(str, args)])
        return code, out.getvalue(), err.getvalue()

    def test_wrong_use_is_explained(self):
        self.assertEqual(self.run_images()[0], 2)

    def test_missing_packages_are_explained(self):
        with mock.patch.dict("sys.modules", {"vitaforge.textures.convert": None}):
            code, _, err = self.run_images("a", "b")
        self.assertEqual(code, 2)
        self.assertIn("requirements-images.txt", err)

    @unittest.skipUnless(READY, "needs requirements-images.txt")
    def test_converts_from_the_command_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "in")
            source.mkdir()
            Image.new("RGB", (64, 64), (200, 10, 10)).save(source / "red.png")
            code, out, _ = self.run_images(source, Path(tmp, "out"))
            self.assertEqual(code, 0)
            self.assertIn("On the Vita", out)
            (source / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\nnope")
            code, out, _ = self.run_images(source, Path(tmp, "out2"))
            self.assertEqual(code, 1)
            self.assertIn("broken", out)
            self.assertEqual(self.run_images(source, Path(tmp, "out"))[0], 1)   # not empty
            self.assertEqual(self.run_images(source, Path(tmp, "o3"), "--recipe", "nope")[0], 1)

    @unittest.skipUnless(READY, "needs requirements-images.txt")
    def test_names_the_console_cannot_show_do_not_crash_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp, "in")
            source.mkdir()
            Image.new("RGB", (8, 8)).save(source / "ok.png")
            (source / "\u661f.png").write_bytes(b"broken")   # listed in the summary
            done = subprocess.run(
                [sys.executable, "-B", forge.__file__, "images", source, Path(tmp, "out")],
                capture_output=True, env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0",
                                          "PYTHONPATH": os.pathsep.join(filter(None, sys.path))})
            self.assertNotIn(b"Traceback", done.stderr)
            self.assertEqual(done.returncode, 1)
            self.assertIn(b"Saved in", done.stdout)


@unittest.skipUnless(READY, "needs requirements-images.txt")
class ConvertTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "in"

    def save(self, name, image):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)

    def convert(self, recipe="", name="out"):
        recipe = parse_recipe(recipe) if "\n" in recipe or not recipe else load_recipe(recipe)
        report = convert.convert_folder(self.source, self.root / name, recipe)
        self.sheets, self.images = {}, {}
        with open(self.root / name / "images.tsv", encoding="utf-8", newline="") as handle:
            for row in csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE):
                if row[0] == "sheet":
                    with Image.open(self.root / name / row[2]) as sheet:   # Pillow reads the DDS as any viewer would
                        self.assertEqual(sheet.size, (int(row[3]), int(row[4])))
                        self.sheets[row[1]] = (sheet.convert("RGBA"), row[5])
                elif row[0] == "image":
                    self.images[(row[1], int(row[2]))] = (row[3], *map(int, row[4:]))
        return report

    def picture(self, name, frame=0, around=0):
        sheet, x, y, width, height, *_ = self.images[(name, frame)]
        return self.sheets[sheet][0].crop((x - around, y - around, x + width + around, y + height + around))

    def format(self, name):
        return self.sheets[self.images[(name, 0)][0]][1]

    def near(self, first, second, tolerance):
        for one, two in zip(first, second, strict=True):
            self.assertAlmostEqual(one, two, delta=tolerance)

    def test_formats_follow_the_contents(self):
        self.save("solid.png", Image.new("RGB", (128, 128), (200, 100, 50)))
        self.save("glass.png", Image.new("RGBA", (128, 128), (200, 100, 50, 128)))
        self.save("tiny.png", Image.effect_noise((20, 20), 90).convert("RGB"))
        report = self.convert()
        self.assertEqual([self.format(n) for n in ("solid", "glass", "tiny")], ["dxt1", "dxt5", "rgba8"])
        self.near(self.picture("solid").getpixel((5, 5)), (200, 100, 50, 255), 6)
        self.near(self.picture("glass").getpixel((5, 5)), (200, 100, 50, 128), 6)
        with Image.open(self.source / "tiny.png") as original:
            self.assertEqual(self.picture("tiny").tobytes(), original.convert("RGBA").tobytes())
        self.assertEqual(report["totals"]["start"]["vita_bytes"], 8192 + 16384 + 32 * 32 * 4)
        self.assertEqual(report["totals"]["start"]["before_bytes"], 2 * 128 * 128 * 4 + 20 * 20 * 4)

    def test_premultiplied_blends(self):
        color = (200, 100, 40, 128)
        for marker in "-+^=":
            self.save(f"effect/{ord(marker)}{marker}0.png", Image.new("RGBA", (256, 256), color))
        self.convert("endless-sky")
        for marker, expected in (("-", (100, 50, 20, 128)), ("+", (100, 50, 20, 0)),
                                 ("^", (100, 50, 20, 32)), ("=", color)):
            with self.subTest(marker):
                name = f"effect/{ord(marker)}"
                self.assertEqual(self.images[(name, 0)][3:], (128, 128, 256, 256))
                self.near(self.picture(name).getpixel((60, 60)), expected, 6)

    def test_edges_are_repeated_around_each_picture(self):
        colors = [(250, 0, 0), (0, 250, 0), (0, 0, 250), (250, 250, 0), (0, 250, 250)]
        recipe = '[[rule]]\npack = "shared"\nformat = "rgba8"\n'
        for index, color in enumerate(colors):
            self.save(f"c{index}.png", Image.new("RGB", (21 + index, 30 - index), color))
        self.convert(recipe)
        for index, color in enumerate(colors):
            around = self.picture(f"c{index}", around=1)
            self.assertEqual(around.getcolors(), [(around.width * around.height, (*color, 255))])

    def test_power_of_two_picture_fills_its_sheet_and_others_get_an_edge(self):
        self.save("full.png", Image.new("RGB", (256, 128), (9, 200, 9)))
        self.save("odd.png", Image.new("RGB", (100, 60), (9, 200, 9)))
        self.convert()
        self.assertEqual(self.sheets[self.images[("full", 0)][0]][0].size, (256, 128))
        sheet, x, y, width, height, *_ = self.images[("odd", 0)]
        self.assertEqual((x, y, width, height, self.sheets[sheet][0].size), (0, 0, 100, 60, (128, 64)))
        self.near(self.sheets[sheet][0].getpixel((100, 60)), (9, 200, 9, 255), 6)

    def test_straight_alpha_has_no_dark_fringe(self):
        image = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        image.paste((240, 240, 240, 255), (32, 32, 95, 95))
        self.save("box.png", image)
        self.convert('[[rule]]\nformat = "rgba8"\nscale = 0.5\n')
        self.assertEqual(self.picture("box").getpixel((15, 30))[3], 0)
        self.assertGreater(self.picture("box").getpixel((15, 30))[0], 220)
        self.assertGreater(self.picture("box").getpixel((47, 30))[0], 235)   # half covered: only alpha drops

    def test_animation_keeps_its_frames_in_order_on_one_sheet(self):
        for frame in range(12):
            self.save(f"ship/a-{frame:02}.png", Image.new("RGBA", (150, 90), (frame * 20, 0, 0, 255)))
        self.convert("endless-sky")
        self.assertEqual(len({self.images[("ship/a", frame)][0] for frame in range(12)}), 1)
        for frame in range(12):
            self.near(self.picture("ship/a", frame).getpixel((40, 20)), (frame * 20, 0, 0, 255), 6)

    def test_never_shrink_marker_and_odd_sizes(self):
        self.save("ship/keep@1x.png", Image.new("RGB", (101, 51)))
        self.save("ship/odd.png", Image.new("RGB", (101, 51)))
        self.save("ship/line.png", Image.new("RGB", (1, 1)))
        self.convert("endless-sky")
        self.assertEqual(self.images[("ship/keep", 0)][3:], (101, 51, 101, 51))
        self.assertEqual(self.images[("ship/odd", 0)][3:], (51, 26, 101, 51))
        self.assertEqual(self.images[("ship/line", 0)][3:], (1, 1, 1, 1))

    def test_oversized_picture_is_shrunk_to_the_limit(self):
        self.save("wide.png", Image.new("RGB", (5000, 40), (1, 2, 3)))
        report = self.convert('[[rule]]\npack = "shared"\n')
        self.assertEqual(self.images[("wide", 0)][3], 4096)
        self.assertIn("4096", report["notes"][0])

    def test_16_bit_grey_is_scaled_not_clipped(self):
        self.save("grey.png", Image.new("I;16", (8, 8), 0x8080))
        self.convert()
        self.near(self.picture("grey").getpixel((1, 1)), (128, 128, 128, 255), 1)

    def test_problems_are_reported(self):
        self.save("a/x-0.png", Image.new("RGB", (8, 8)))
        self.save("a/x-2.png", Image.new("RGB", (8, 9)))
        self.save("a/x-0.jpg", Image.new("RGB", (8, 8)))
        frames = [Image.new("RGB", (8, 8), color) for color in ("red", "blue")]
        (self.source / "a").mkdir(exist_ok=True)
        frames[0].save(self.source / "a/anim.gif", save_all=True, append_images=frames[1:])
        (self.source / "a/bad.png").write_bytes(b"no")
        (self.source / "a/readme.txt").write_text("not an image", encoding="utf-8")
        report = self.convert("endless-sky")
        notes = "\n".join(report["notes"])
        for expected in ("same image and frame number", "do not run 0, 1, 2", "not all the same size", "animation"):
            self.assertIn(expected, notes)
        self.assertEqual(len(report["failed"]), 1)
        self.assertNotIn(("a/bad", 0), self.images)

    def test_damaged_file_does_not_stop_the_run(self):
        self.save("good.png", Image.new("RGB", (64, 64), (9, 99, 200)))
        self.save("damaged.avif", Image.new("RGB", (64, 64), (9, 99, 200)))
        data = bytearray((self.source / "damaged.avif").read_bytes())
        start = data.find(b"mdat") + 12
        data[start:start + 28] = bytes(28)
        (self.source / "damaged.avif").write_bytes(data)
        report = self.convert()
        self.assertEqual(len(report["failed"]), 1)
        self.assertIn("damaged", report["failed"][0])
        self.assertIn(("good", 0), self.images)

    def test_disguised_file_is_not_passed_to_another_program(self):
        self.save("good.png", Image.new("RGB", (64, 64), (9, 99, 200)))
        (self.source / "disguised.png").write_bytes(
            b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 50 50\n%%EndComments\nshowpage\n%%EOF\n")
        with mock.patch("PIL.EpsImagePlugin.Ghostscript") as ghostscript:
            report = self.convert()
        ghostscript.assert_not_called()
        self.assertEqual(len(report["failed"]), 1)
        self.assertIn(("good", 0), self.images)

    def test_reports_do_not_record_where_the_images_are(self):
        self.save("good.png", Image.new("RGB", (64, 64), (9, 99, 200)))
        self.save("locked.png", Image.new("RGB", (64, 64), (9, 99, 200)))
        (self.source / "junk.png").write_bytes(b"not an image")
        (self.source / "empty.png").write_bytes(b"")
        read = Path.read_bytes

        def refuse(path):
            if path.name == "locked.png":
                raise PermissionError(13, "Permission denied", str(path))
            return read(path)

        with mock.patch.object(Path, "read_bytes", refuse):
            report = self.convert()
        self.assertEqual(report["failed"], [
            "empty: this is not an image that can be read.",
            "junk: this is not an image that can be read.",
            "locked: Permission denied"])
        for name in ("report.txt", "report.json"):
            text = (self.root / "out" / name).read_text(encoding="utf-8")
            self.assertNotIn(self.root.name, text, name)

    def test_name_that_is_not_text_is_left_out(self):
        self.save("good.png", Image.new("RGB", (8, 8)))
        try:
            (self.source / "bad\udcff.png").write_bytes((self.source / "good.png").read_bytes())
        except OSError:
            self.skipTest("this system does not allow such names")
        report = self.convert()
        self.assertEqual(list(self.images), [("good", 0)])
        self.assertIn("not valid text", report["notes"][0])

    def test_enormous_picture_is_refused_before_it_is_decoded(self):
        self.save("good.png", Image.new("RGB", (8, 8)))
        self.save("huge.png", Image.new("1", (8200, 8200)))
        report = self.convert()
        self.assertEqual(len(report["failed"]), 1)
        self.assertIn("8200x8200", report["failed"][0])

    @unittest.skipUnless(os.name == "nt", "Windows permissions")
    def test_the_images_have_the_permissions_of_the_folder_they_are_in(self):
        self.save("a.png", Image.new("RGBA", (16, 16), "red"))
        icacls(self.root, "/grant", "*S-1-1-0:(OI)(CI)R")
        self.convert()
        (self.root / "plain").mkdir()
        self.assertEqual(permissions(self.root / "out"), permissions(self.root / "plain"))

    def test_large_pictures_are_converted_one_at_a_time(self):
        for name in "abcd":
            self.save(f"{name}.png", Image.new("RGB", (64, 64), (9, 9, 9)))
        busy, most, guard, original = 0, 0, threading.Lock(), convert.convert_image

        def slow(*args):
            nonlocal busy, most
            with guard:
                busy += 1
                most = max(most, busy)
            time.sleep(0.05)
            with guard:
                busy -= 1
            return original(*args)

        with (mock.patch.object(convert, "LARGE_PICTURE", 1000), mock.patch.object(convert, "convert_image", slow),
              mock.patch.object(convert, "PREVIEWS", 0), mock.patch.object(convert.os, "cpu_count", return_value=4)):
            self.convert()
        self.assertEqual(most, 1)

    def test_source_is_untouched_and_results_repeat(self):
        noise = Image.effect_noise((90, 70), 60).convert("RGB")
        for name in ("ship/a.png", "ship/b.png", "land/c.png"):
            self.save(name, noise)
        before = {path: path.read_bytes() for path in self.source.rglob("*.png")}
        self.convert("endless-sky", "one")
        self.convert("endless-sky", "two")
        self.assertEqual(before, {path: path.read_bytes() for path in self.source.rglob("*.png")})
        one, two = ({path.relative_to(self.root / name).as_posix(): path.read_bytes()
                     for path in (self.root / name).rglob("*") if path.is_file()} for name in ("one", "two"))
        self.assertEqual(one, two)
        report = json.loads(one["report.json"])
        self.assertEqual({sheet["file"] for sheet in report["sheets"]}, {name for name in one if name.endswith(".dds")})

    def test_bad_folders_leave_nothing_behind(self):
        with self.assertRaises(convert.ConvertError):
            self.convert()
        self.save("a.png", Image.new("RGB", (8, 8)))
        with self.assertRaises(convert.ConvertError):
            convert.convert_folder(self.source, self.source / "out", parse_recipe(""))
        with mock.patch.object(convert, "_preview", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.convert()
        self.assertEqual([path.name for path in self.root.iterdir()], ["in"])


if __name__ == "__main__":
    unittest.main()
