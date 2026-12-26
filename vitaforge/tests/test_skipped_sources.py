"""Check files reads code wherever it is, and says what it did not read."""
import json
import tempfile
import unittest
from pathlib import Path

from vitaforge.core import port_draft
from vitaforge.core.inspections import run_inspection
from vitaforge.core.limits import Limits
from vitaforge.core.projects import ProjectError

ART_FOLDERS = ("data", "assets", "res", "resources", "content", "media", "gfx", "game")
CMAKE = "cmake_minimum_required(VERSION 3.16)\nproject(sample C)\n"
MAIN = "#include <SDL2/SDL.h>\nint main(void) { SDL_CreateRenderer(0, -1, 0); return 0; }\n"
SMALL = Limits(max_source_file_bytes=4096)
BIG = "/* padding */\n" * 400 + "void old(void) { glBegin(0); }\n"


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.source = self.tmp / "source"
        write(self.source, "CMakeLists.txt", CMAKE)

    def check(self, limits=None):
        result = run_inspection("source", self.source, limits)
        self.assertEqual(result["status"], "complete", result["details_text"])
        return result

    def messages(self, result, category):
        return " ".join(f["message"] for f in result["findings"] if f["category"] == category)


class CodeInArtworkFolderTests(Case):
    def test_code_is_read_in_every_artwork_folder_name(self):
        for name in ART_FOLDERS:
            with self.subTest(folder=name):
                source = self.tmp / f"in-{name}"
                write(source, "CMakeLists.txt", CMAKE)
                write(source, f"{name}/main.c", MAIN)
                result = run_inspection("source", source)
                self.assertEqual(result["status"], "complete", result["details_text"])
                self.assertEqual(result["data"]["project"]["c_files"], 1, result["summary"])
                self.assertIn("sdl2", [d["id"] for d in result["data"]["dependencies"]])
                self.assertNotIn("No C/C++ source", " ".join(result["blockers"]))

    def test_artwork_in_that_folder_is_still_counted_as_artwork(self):
        write(self.source, "game/main.c", MAIN)
        write(self.source, "game/readme.txt", "notes")
        assets = self.check()["data"]["assets"]
        self.assertTrue(assets["found"])
        self.assertEqual(Path(assets["dir"]).name, "game")
        self.assertEqual(assets["files"], 2)

    def test_code_below_the_folder_named_by_vita_toml_is_read(self):
        write(self.source, "vita.toml", '[assets]\nsource = "stuff"\n')
        write(self.source, "stuff/deeper/main.c", MAIN)
        self.assertEqual(self.check()["data"]["project"]["c_files"], 1)

    def test_shaders_and_build_files_there_are_read(self):
        write(self.source, "main.c", MAIN)
        write(self.source, "data/shaders/a.frag", "#version 330 core\n")
        write(self.source, "data/CMakeLists.txt", "find_package(SDL2_mixer)\n")
        report = self.check()["data"]
        self.assertIn("330 core", report["graphics"]["glsl_versions"])
        self.assertEqual(report["graphics"]["shader_files"], 1)
        self.assertTrue(any("find_package(SDL2_mixer)" in d["evidence"] for d in report["dependencies"]))


class NotReadTests(Case):
    def test_one_large_file_does_not_stop_the_check(self):
        write(self.source, "src/main.c", MAIN)
        write(self.source, "src/huge.c", BIG)
        result = self.check(SMALL)
        self.assertIn("sdl2", [d["id"] for d in result["data"]["dependencies"]])
        self.assertEqual(result["data"]["graphics"]["gl_features"], [], "the large file was read anyway")
        message = self.messages(result, "Source files not read")
        self.assertIn("src/huge.c", message)
        self.assertIn("4.0 KiB", message)
        self.assertEqual([f["severity"] for f in result["findings"]
                          if f["category"] == "Source files not read"], ["warning"])
        self.assertIn("src/huge.c", result["details_text"])
        self.assertIn("1 file not read", result["summary"])

    def test_large_shaders_build_files_and_artwork_folder_code_are_skipped_too(self):
        write(self.source, "main.c", MAIN)
        for name in ("shaders/a.frag", "extra/CMakeLists.txt", "data/table.c"):
            write(self.source, name, BIG)
        message = self.messages(self.check(SMALL), "Source files not read")
        for name in ("shaders/a.frag", "extra/CMakeLists.txt", "data/table.c"):
            self.assertIn(name, message)

    def test_a_long_list_of_large_files_is_cut_short_and_counted(self):
        write(self.source, "main.c", MAIN)
        for number in range(130):
            write(self.source, f"src/big{number:03d}.c", BIG)
        result = self.check(SMALL)
        message = self.messages(result, "Source files not read")
        self.assertIn("130", message)
        self.assertIn("more", message)
        self.assertLess(len(message), 6000)
        self.assertLessEqual(len(result["data"]["not_read"]["files"]), 50)
        self.assertEqual(result["data"]["not_read"]["files_total"], 130)
        self.assertLess(len(json.dumps(result)), 200_000)

    def test_large_files_do_not_use_up_the_total_allowance(self):
        write(self.source, "main.c", MAIN)
        write(self.source, "huge.c", BIG)
        self.check(Limits(max_source_file_bytes=4096, max_source_read_bytes=2048))

    def test_the_total_allowance_still_stops_the_check(self):
        write(self.source, "main.c", MAIN)
        result = run_inspection("source", self.source, Limits(max_source_read_bytes=64))
        self.assertEqual(result["status"], "error")
        self.assertIn("limit", result["details_text"])

    def test_the_asset_entry_allowance_still_stops_the_check(self):
        for number in range(6):
            write(self.source, f"data/{number}.c", "int x;\n")
        result = run_inspection("source", self.source, Limits(max_source_asset_entries=3))
        self.assertEqual(result["status"], "error")
        self.assertIn("asset entry limit", result["details_text"])

    def test_skipped_folders_are_named_with_a_reason(self):
        write(self.source, "main.c", MAIN)
        write(self.source, "build/generated.c", "int x;\n")
        write(self.source, ".vscode/settings.json", "{}\n")
        write(self.source, "data/out/table.c", "int y;\n")
        write(self.source, "cmake-out/CMakeCache.txt", "x\n")
        result = self.check()
        message = self.messages(result, "Folders not read")
        for name in ("build", ".vscode", "data/out", "cmake-out"):
            self.assertIn(name, message)
        self.assertIn("build output", message.lower())
        self.assertIn("editor and cache files", message.lower())
        self.assertEqual({f["severity"] for f in result["findings"] if f["category"] == "Folders not read"}, {"info"})
        self.assertEqual(result["data"]["project"]["c_files"], 1)

    def test_version_control_folders_are_not_mentioned(self):
        # Most downloaded games have one, and it never holds code of theirs that a check should read.
        write(self.source, "main.c", MAIN)
        for name in (".git/config", ".hg/hgrc", "data/.svn/entries"):
            write(self.source, name, "x\n")
        result = self.check()
        self.assertNotIn("Folders not read", [f["category"] for f in result["findings"]])
        self.assertNotIn("Not read", result["details_text"])
        self.assertEqual((result["data"]["not_read"]["folders"], result["data"]["not_read"]["folders_total"]), ([], 0))

    def test_nothing_is_said_when_everything_was_read(self):
        write(self.source, "main.c", MAIN)
        result = self.check()
        categories = [f["category"] for f in result["findings"]]
        self.assertNotIn("Folders not read", categories)
        self.assertNotIn("Source files not read", categories)
        self.assertNotIn("not read", result["summary"])


class DraftKeepsItsLimitTests(Case):
    """Build package compiles what it finds, so it still refuses a file it cannot read."""

    def test_large_source_file_still_stops_a_draft_with_a_plain_error(self):
        write(self.source, "main.c", MAIN)
        for name in ("huge.c", "game/huge.c"):
            with self.subTest(name=name):
                path = write(self.source, name, BIG)
                with self.assertRaises(ProjectError) as caught:
                    port_draft.draft(self.source, SMALL)
                self.assertIn("limit", str(caught.exception))
                path.unlink()


if __name__ == "__main__":
    unittest.main()
