"""Check files: what counts as a blocker, and whether a beginner can follow what it says."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vitaforge.core import port_draft
from vitaforge.core.inspections import run_inspection, scan
from vitaforge.core.limits import Limits

GAME = '#include "SDL.h"\nint main(int argc, char *argv[])\n{\n  SDL_CreateWindow("g", 0, 0, 640, 480, 0);\n  return 0;\n}\n'
OTHER = "int {}(void) {{ return 1; }}\n"
QT_TOOL = "#include <QtCore/QCoreApplication>\nint main(int argc, char *argv[]) {\n  return 0;\n}\n"
QT_APP = "#include <QApplication>\nint main(int argc, char *argv[]) {\n  return 0;\n}\n"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "source"
        self.outside = Path(tmp.name) / "outside"

    def write(self, files: dict) -> None:
        for name, text in files.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def check(self, files: dict | None = None, limits=None) -> dict:
        self.write(files or {})
        result = run_inspection("source", self.source, limits)
        self.assertEqual(result["status"], "complete", result["details_text"])
        return result

    def said(self, result, severity=None) -> str:
        return "\n".join(f["message"] for f in result["findings"] if severity in (None, f["severity"]))

    def library(self, result, key):
        return next((d for d in result["data"]["dependencies"] if d["id"] == key), None)


class SeparateProgramTests(Case):
    game = {"Makefile": "all:\n", "main.cpp": GAME, "a.cpp": OTHER.format("a"), "b.cpp": OTHER.format("b")}

    def test_a_tool_beside_the_game_does_not_block_it(self):
        result = self.check({**self.game, "CreateScaledGfx/main.cpp": QT_TOOL})
        self.assertEqual(result["blockers"], [])
        self.assertIn("0 blocker(s)", result["summary"])
        self.assertIn("only CreateScaledGfx uses it", self.said(result, "warning"))
        self.assertEqual(self.library(result, "qt")["only_in"], ["CreateScaledGfx"])

    def test_every_file_of_the_tool_belongs_to_it(self):
        result = self.check({**self.game, "c.cpp": OTHER.format("c"), "tools/pack/src/main.cpp": QT_TOOL,
                             "tools/pack/ui/window.h": "#include <QWidget>\n"})
        self.assertEqual(result["blockers"], [])

    def test_a_tool_that_draws_with_direct3d_or_vulkan_does_not_block_the_game(self):
        tool = ("#include <d3d9.h>\nint main() { Direct3DCreate9(1); vkCreateInstance(0, 0, 0); return 0; }\n")
        result = self.check({**self.game, "viewer/main.cpp": tool})
        self.assertEqual(result["blockers"], [])
        self.assertNotIn(result["data"]["graphics"]["api"], ("Direct3D", "Vulkan"))
        for name in ("Direct3D", "Vulkan"):
            self.assertIn(name, self.said(result, "warning"))

    def assert_blocked(self, files, name="Qt"):
        result = self.check(files)
        self.assertTrue(any(name in b for b in result["blockers"]), result["findings"])

    def test_a_qt_game_is_blocked(self):
        self.assert_blocked({"Makefile": "all:\n", "src/main.cpp": QT_APP, "src/a.cpp": OTHER.format("a")})

    def test_a_qt_game_in_a_small_folder_with_tests_beside_it_is_blocked(self):
        self.assert_blocked({"Makefile": "all:\n", "app/main.cpp": QT_APP, "tests/main.cpp": GAME,
                             **{f"engine/{n}.cpp": OTHER.format(n) for n in "abcdef"}})

    def test_a_qt_game_beside_code_that_opens_no_window_is_blocked(self):
        self.assert_blocked({"Makefile": "all:\n", "app/main.cpp": QT_APP, "server/main.cpp": "int main() { return 0; }\n",
                             **{f"engine/{n}.cpp": OTHER.format(n) for n in "abcdef"}})

    def test_qt_used_by_the_game_as_well_as_a_tool_is_blocked(self):
        self.assert_blocked({**self.game, "menu.cpp": "#include <QWidget>\n", "tool/main.cpp": QT_TOOL})

    def test_a_folder_the_game_includes_from_is_part_of_the_game(self):
        self.assert_blocked({**self.game, "ui/main.cpp": QT_TOOL, "ui/panel.h": "#include <QWidget>\n",
                             "c.cpp": '#include "ui/panel.h"\n'})

    def test_a_qt_folder_without_a_program_of_its_own_is_part_of_the_game(self):
        self.assert_blocked({**self.game, "ui/panel.cpp": "#include <QWidget>\n"})

    def test_a_shader_inside_the_code_is_not_a_program(self):
        shader = 'const char *s = R"(\nvoid main() {\n}\n)";\nvoid open() { SDL_CreateWindow("", 0, 0, 1, 1, 0); }\n'
        self.assert_blocked({"Makefile": "all:\n", "app/main.cpp": QT_APP, "engine/draw.cpp": shader,
                             "engine/a.cpp": OTHER.format("a"), "engine/b.cpp": OTHER.format("b")})

    def test_a_draft_says_the_library_is_the_tools(self):
        self.write({**self.game, "CreateScaledGfx/main.cpp": QT_TOOL})
        self.assertIn("Qt is used only in CreateScaledGfx", "\n".join(port_draft.draft(self.source)["notes"]))


class LibraryListTests(Case):
    def test_sdl_add_ons_included_without_a_folder_are_listed(self):
        for style in ('"{}"', "<{}>"):
            for name in ("mixer", "image", "ttf", "net"):
                with self.subTest(style=style, name=name):
                    result = self.check({"Makefile": "all:\n", "main.c":
                                         '#include "SDL.h"\n#include ' + style.format(f"SDL_{name}.h") + "\n"})
                    self.assertIsNotNone(self.library(result, f"sdl2_{name}"))

    def test_an_sdl_1_2_game_is_not_given_sdl2_add_ons(self):
        result = self.check({"Makefile": "all:\n", "main.c": '#include <SDL/SDL.h>\n#include "SDL_mixer.h"\n'})
        self.assertIsNone(self.library(result, "sdl2_mixer"))

    def test_a_library_behind_a_build_option_is_listed_but_not_linked_by_a_draft(self):
        self.write({"Makefile": "EXTRA = -DWITH_NETWORK\n", "main.c": GAME,
                    "net.h": '#ifndef NET_H\n#define NET_H\n#ifdef WITH_NETWORK\n#\tinclude "SDL_net.h"\n#endif\n#endif\n'})
        self.assertEqual(self.library(self.check(), "sdl2_net")["only_if"], "WITH_NETWORK")
        draft = port_draft.draft(self.source)
        self.assertNotIn("SDL2_net", draft["cmake"])
        self.assertIn("WITH_NETWORK", "\n".join(draft["notes"]))

    def test_a_library_always_included_is_linked_by_a_draft(self):
        self.write({"main.c": GAME, "net.h": '#ifndef NET_H\n#define NET_H\n#include "SDL_net.h"\n#endif\n'})
        self.assertIn("SDL2_net", port_draft.draft(self.source)["cmake"])


class PlainWordsTests(Case):
    def test_findings_have_no_porting_jargon(self):
        headers = ("windows.h", "X11/Xlib.h", "dinput.h", "dsound.h", "GLFW/glfw3.h", "SFML/Graphics.hpp", "fmod.h", "bass.h",
                   "steam/steam_api.h", "lua.h", "sqlite3.h", "SDL3_mixer/SDL_mixer.h", "GL/glew.h", "bink.h")
        code = "".join(f"#include <{h}>\n" for h in headers) + (
            'int main() { SDLNet_Init(); fopen("C:\\\\game\\\\a.dat", "r"); SDL_StartTextInput(); FMOD_Init(); return 0; }\n')
        result = self.check({"Makefile": "all:\n", "main.c": code})
        said = self.said(result) + result["details_text"]
        for jargon in ("platform-layer", "platform layer", "strip or keep", "Strip or keep", "intake", "vdpm package",
                       "add a CMake build first", "references/", "(replace)", "(build)", "(strip)", "IME dialog for typing"):
            self.assertNotIn(jargon, said)

    def test_a_missing_cmake_build_is_a_note_that_points_to_build_package(self):
        result = self.check({"Makefile": "all:\n", "main.c": GAME})
        note = next(f for f in result["findings"] if "CMake" in f["message"])
        self.assertEqual(note["severity"], "info")
        self.assertIn("Build package", note["message"])

    def test_the_limits_line_only_points_to_a_list_that_exists(self):
        result = self.check({"Makefile": "all:\n", "main.c": GAME, ".git/config": "x\n"})
        self.assertIn("Nothing was left out", result["limitations"][1])
        result = self.check({"build/a.c": "int x;\n"})
        self.assertIn("The findings list what was left out", result["limitations"][1])


class CannotBeOpenedTests(Case):
    base = {"Makefile": "all:\n", "main.c": GAME}

    def link(self, name, target):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.symlink_to(target)
        except OSError:
            self.skipTest("links cannot be made here")

    def test_broken_and_circular_links_are_listed(self):
        self.write(self.base)
        for name in ("src/gone.c", "data/gone.glsl"):
            self.link(name, "nowhere")
        self.link("loop.c", "loop.c")
        said = self.said(self.check(), "warning")
        for name in ("src/gone.c", "data/gone.glsl", "loop.c"):
            self.assertIn(name, said)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs named pipes")
    def test_a_special_file_is_listed_and_not_opened(self):
        self.write(self.base)
        os.mkfifo(self.source / "pipe.c")
        self.assertIn("pipe.c", self.said(self.check(), "warning"))

    def test_links_that_leave_the_source_are_still_refused(self):
        self.write(self.base)
        self.outside.write_text("int x;\n", encoding="utf-8")
        for target in (self.outside, self.outside.with_name("missing")):
            with self.subTest(target=target.name):
                self.link("away.c", target)
                self.assertEqual(run_inspection("source", self.source)["status"], "error")
                (self.source / "away.c").unlink()

    def test_folders_that_refuse_to_open_are_listed(self):
        self.write({**self.base, "locked/a.c": "int a;\n", "data/locked/b.c": "int b;\n"})
        real = os.scandir

        def scandir(path="."):
            if Path(path).name == "locked":
                raise PermissionError(13, "Permission denied", str(path))
            return real(path)

        with patch("os.scandir", scandir):
            result = self.check()
            notes = "\n".join(port_draft.draft(self.source)["notes"])
        for name in ("locked", "data/locked"):
            self.assertIn(name, [f["path"] for f in result["data"]["not_read"]["folders"]])
        self.assertIn("Could not be opened: data/locked, locked", self.said(result))
        self.assertIn("locked (could not be opened)", notes)

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 0)() == 0, "needs permissions that apply")
    def test_really_locked_folders_are_listed(self):
        for mode in (0o000, 0o444):
            with self.subTest(mode=oct(mode)):
                self.write({**self.base, "src/a.c": "int a;\n", "data/art/b.png": "x"})
                for name in ("src", "data/art"):
                    (self.source / name).chmod(mode)
                try:
                    result = self.check()
                finally:
                    for name in ("src", "data/art"):
                        (self.source / name).chmod(0o755)
                self.assertEqual([f["path"] for f in result["data"]["not_read"]["folders"]], ["data/art", "src"])

    def test_skipped_files_with_long_similar_paths_are_counted_separately(self):
        skipped = scan.Skipped(self.source)
        for name in ("a.c", "b.c"):
            skipped.file(self.source / ("d" * 240) / name, "too large", 1)
        report = skipped.report()
        self.assertEqual(report["files_total"], 2)
        self.assertLessEqual(max(len(f["path"]) for f in report["files"]), 200)


if __name__ == "__main__":
    unittest.main()
