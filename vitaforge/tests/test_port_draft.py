"""Drafting a Vita build. The last test runs a real VitaSDK build and is skipped where there is none."""
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from time import monotonic, sleep

from vitaforge.builder import linux_build
from vita_porter import init as porter_init
from vitaforge.core import packaging, port_draft
from vitaforge.core.projects import ProjectError, ProjectStore
from vitaforge.ui.inspection_job import BuildJob


def make(root: Path, files: dict) -> Path:
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, encoding="utf-8")
    return root


GAME = {
    "configure.ac": (
        'AC_INIT([brick],[2.0])\n'
        'configdir=.brickrc\n'
        'CFLAGS="$CFLAGS -DCONFIGDIR=\\\\\\"$configdir\\\\\\""\n'
        'CFLAGS="$CFLAGS -DSRC_DIR=\\\\\\"$datdir\\\\\\" -DSAVEDIR=\\\\\\"$hs\\\\\\""\n'
        'case $host in mingw*)\n\tCFLAGS="$CFLAGS -DWIN32"\n;; esac\n'),
    "src/main.c": "#include <stdio.h>\n#include \"game.h\"\nint main(void) { puts(SRC_DIR); puts(SAVEDIR); return score(); }\n",
    "src/game.c": "#include \"game.h\"\nint score(void) { return 0; }\n",
    "src/game.h": "int score(void);\n",
    "src/levels/one": "level\n",
    "tests/test_main.c": "int main(void) { return 1; }\n",
    "win32/glue.c": "#include <windows.h>\n",
    "po/de.po": "text\n",
}


class DraftTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_draft_picks_game_sources_settings_and_data(self):
        source = make(self.root / "brick", GAME)
        draft = port_draft.draft(source)
        cmake = draft["cmake"]
        self.assertIn('"src/main.c"', cmake)
        self.assertNotIn("test_main", cmake)
        self.assertNotIn("glue.c", cmake)
        self.assertIn('SRC_DIR=\\"app0:data\\"', cmake)
        self.assertRegex(cmake, r'SAVEDIR=\\"ux0:data/brick-draft-[0-9a-f]{8}\\"')
        # A folder name taken from the source could reach the real game's saves: it is the draft's own.
        self.assertRegex(cmake, r'CONFIGDIR=\\"brick-draft-[0-9a-f]{8}\\"')
        self.assertNotIn("WIN32", cmake)
        self.assertIn('FILE "${CMAKE_SOURCE_DIR}/src/levels" "data/levels"', cmake)
        self.assertNotIn("/po", cmake)
        self.assertRegex(draft["title_id"], r"^[A-Z]{4}\d{5}$")
        self.assertEqual(draft["name"], "brick")

    def test_title_id_and_save_folder_are_the_drafts_own(self):
        source = make(self.root / "brick", GAME)
        other = make(self.root / "elsewhere" / "brick", GAME)
        here = port_draft.draft_identity(self.root / "project", source)
        self.assertEqual(here, port_draft.draft_identity(self.root / "project", source))
        drafts = [port_draft.draft(source, identity=here),
                  port_draft.draft(source, identity=port_draft.draft_identity(self.root / "second", source)),
                  port_draft.draft(other, identity=port_draft.draft_identity(self.root / "project", other))]
        self.assertEqual(len({d["title_id"] for d in drafts}), 3)
        for d in drafts:
            self.assertNotEqual(d["title_id"], porter_init.suggest_title_id("brick"))  # a porter-made port's
            self.assertRegex(d["title_id"], r"^VFD[A-Z]\d{5}$")
            self.assertNotIn('ux0:data/brick\\"', d["cmake"])
            self.assertIn("fixed save path in its own code", " ".join(d["notes"]))
        self.assertEqual(port_draft.draft(source)["title_id"], port_draft.draft(source)["title_id"])

    def test_a_save_path_written_into_the_build_settings_is_redirected(self):
        source = make(self.root / "brick", {
            "Makefile": 'CFLAGS += -DSLOT_FILE=\\"ux0:data/brick/slot.sav\\"\n',
            "main.c": "int main(void) { return 0; }\n"})
        cmake = port_draft.draft(source)["cmake"]
        self.assertRegex(cmake, r"ux0:data/brick-draft-[0-9a-f]{8}/slot\.sav")

    def settings(self, configure="", makefile="", folders=()):
        files = {"main.c": "int main(void) { return 0; }\n", **{f"{f}/a.txt": "a\n" for f in folders}}
        if configure:
            files["configure.ac"] = "AC_INIT([brick],[1.0])\n" + configure
        if makefile:
            files["Makefile"] = makefile
        source = make(self.root / f"s{len(list(self.root.iterdir()))}" / "brick", files)
        draft = port_draft.draft(source)
        mine = port_draft.draft_ids("brick", port_draft.draft_identity(source))[1]
        found = dict(line.strip()[1:-1].replace('\\"', "").split("=", 1)
                     for line in draft["cmake"].splitlines() if line.startswith('  "') and "=" in line)
        unclear = next((n for n in draft["notes"] if "cannot tell" in n), "")
        return found, mine, unclear

    def test_read_only_folders_are_not_pointed_at_the_save_folder(self):
        found, mine, unclear = self.settings(
            configure=('picdir=pictures\nsounds=sfx\n'
                       'CFLAGS="-DPICTURE_DIR=\\\"$picdir\\\" -DSOUNDDIR=\\\"$sounds\\\" '
                       '-DPREFIX=\\\"/usr/local\\\" -DSEARCH_PATHS=\\\"/usr/share\\\""\n'),
            makefile='CFLAGS += -DSPRITE_FILE=\\"ux0:data/brick/sprites.dat\\" -DLOGO_PATH=\\"logo\\"\n',
            folders=["pictures"])
        self.assertEqual(found["PICTURE_DIR"], "app0:data/pictures")  # where the package puts that folder
        self.assertEqual(found["SOUNDDIR"], "app0:data")
        self.assertEqual(found["PREFIX"], "app0:data")
        self.assertEqual(found.pop("SPRITE_FILE"), f"ux0:data/{mine}/sprites.dat")  # it could be written to
        self.assertEqual(found["LOGO_PATH"], "app0:data")
        self.assertNotIn(mine, " ".join(found.values()))
        for clear in ("PICTURE_DIR", "PREFIX", "SPRITE_FILE"):
            self.assertNotIn(clear, unclear)

    def test_save_and_config_settings_are_redirected(self):
        found, mine, unclear = self.settings(
            configure=('configdir=.brickrc\nCFLAGS="-DCONFIG_DIR_NAME=\\\"$configdir\\\" '
                       '-DDOTDIR=\\\"$configdir\\\" -DHISCOREDIR=\\\"$localstatedir\\\" '
                       '-DUSERDATA_DIR=\\\"$x\\\""\n'),
            makefile='CFLAGS += -DPROGRESS=\\"ux0:data/brick/progress.sav\\"\n')
        self.assertEqual((found["CONFIG_DIR_NAME"], found["DOTDIR"]), (mine, mine))
        self.assertEqual((found["HISCOREDIR"], found["USERDATA_DIR"]), (f"ux0:data/{mine}",) * 2)
        self.assertEqual(found["PROGRESS"], f"ux0:data/{mine}/progress.sav")
        self.assertEqual(unclear, "")

    def test_unclear_folder_settings_are_left_alone_and_listed(self):
        found, mine, unclear = self.settings(
            configure='gamedir=.brick\nCFLAGS="-DGAMEDIR=\\\"$gamedir\\\""\n',
            makefile='CFLAGS += -DEXTRA_FILE=\\"ux0:data/brick/extra.bin\\"\n')
        self.assertEqual(found["EXTRA_FILE"], f"ux0:data/{mine}/extra.bin")
        self.assertNotIn(mine, found["GAMEDIR"])
        self.assertIn(f"GAMEDIR={found['GAMEDIR']}", unclear)
        self.assertNotIn("EXTRA_FILE", unclear)  # no longer left alone

    def test_no_vita_path_in_the_settings_can_reach_outside_the_drafts_folder(self):
        paths = {  # setting: (what the makefile says, where the draft must point it below its own folder)
            "GAME_DATA": ("ux0:data/brick/", "/"),  # reads like a read-only folder
            "SPRITE_BANK": ("ux0:data/brick/sprites.dat", "/sprites.dat"),
            "MUSIC": ("UX0:/data/brick", ""),
            "DATA_ROOT": ("ux0:data/", "/"),
            "BANK_DATA": ("ux0:data/bank.dat", "/bank.dat"),
            "LEVEL_FORMAT": ("ux0:data/%s/levels", "/%s/levels"),
            "ASSET_HOME_ELSEWHERE": ("ux0:brick/assets", "/brick/assets"),
            "PICTURES": ("uma0:data/brick/pics/", "/pics/"),
            "SAVE_DIR": ("ux0:data/brick/", "/"),
            "DATA_DIR_NAME": ("ux0:data/brick", ""),
        }
        makefile = "".join(f'CFLAGS += -D{key}=\\"{value}\\"\n' for key, (value, _) in paths.items())
        found, mine, _ = self.settings(makefile=makefile + "CFLAGS += -DSOUNDS=ux0:data/brick\n")
        for key, (_, below) in paths.items():
            with self.subTest(key):
                self.assertEqual(found[key], f"ux0:data/{mine}{below}")
        self.assertEqual(found["SOUNDS"], f"ux0:data/{mine}")

    def test_a_save_path_built_from_a_make_variable_still_gets_the_drafts_folder(self):
        found, mine, _ = self.settings(makefile='CFLAGS += -DSAVE_DIR=\\"ux0:data/$(NAME)/\\"\n')
        self.assertEqual(found["SAVE_DIR"], f"ux0:data/{mine}")

    def test_moved_vita_paths_say_why_and_which_file_to_edit(self):
        source = make(self.root / "brick", {
            "main.c": "int main(void) { return 0; }\n",
            "Makefile": 'CFLAGS += -DGAME_DATA=\\"ux0:data/brick/\\"\n'})
        draft = port_draft.draft(source, folder="vita-port/brick-0123")
        note = next(n for n in draft["notes"] if "GAME_DATA" in n and "was ux0:data/brick/" in n)
        for part in ("real port", "files", "vita-port/brick-0123/CMakeLists.txt", "ux0:data/brick-draft-"):
            self.assertIn(part, note)
        self.assertLess(draft["notes"].index(note), 3)  # the report shows only the first few

    def test_vita_paths_written_in_the_code_are_named_with_their_file(self):
        source = make(self.root / "brick", {
            "src/main.c": '#define DATA_PATH "ux0:data/brick/"\n// "ux0:data/commented/"\n'
                          "int main(void) { return 0; }\n",
            "src/save.h": 'static const char *slot = "ux0:data/brick/slot.sav";\n'})
        notes = port_draft.draft(source)["notes"]
        note = next(n for n in notes if "written in the game's own code" in n)
        for part in ("src/main.c", "ux0:data/brick/", "src/save.h", "real port", "VitaForge does not change"):
            self.assertLess(notes.index(note), 3)
            self.assertIn(part, note)
        self.assertNotIn("commented", note)
        plain = make(self.root / "plain", {"main.c": "int main(void) { return 0; }\n"})
        self.assertFalse([n for n in port_draft.draft(plain)["notes"] if "written in the game's own code" in n])

    def test_a_saved_draft_that_points_at_a_real_folder_is_reported(self):
        cmake = ('  "GAME_DATA=\\"ux0:data/brick/\\""\n  "SAVE=\\"ux0:data/brick-draft-0123abcd/a\\""\n'
                 '# was ux0:data/comment\n  "B=\\"ux0:data/brick/\\""\n')
        self.assertEqual(port_draft.shared_paths(cmake), ["ux0:data/brick/"])
        result = packaging.build_result(
            {"name": "brick", "path": "brick"},
            {"ok": False, "stage": "build", "errors": [], "overlay": {"files": 1},
             "draft_folder": "vita-port/brick-0123", "shared_paths": ["ux0:data/brick/"]}, None)
        warning = next(f for f in result["findings"] if f["category"] == "Draft can reach other files")
        self.assertEqual(warning["severity"], "warning")
        for part in ("ux0:data/brick/", "vita-port/brick-0123/CMakeLists.txt", "real port"):
            self.assertIn(part, warning["message"])

    def test_the_add_data_note_names_the_drafts_folder(self):
        source = make(self.root / "brick", GAME)
        notes = " ".join(port_draft.draft(source, folder="vita-port/brick-0123456789ab")["notes"])
        self.assertIn("this project's vita-port/brick-0123456789ab/add-data folder", notes)

    def test_windows_line_endings_give_the_same_draft(self):
        unix, windows = self.root / "a" / "brick", self.root / "b" / "brick"
        for root, ending in ((unix, b"\n"), (windows, b"\r\n")):
            make(root, GAME)
            for path in root.rglob("*"):
                if path.is_file():
                    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", ending))
        self.assertEqual(port_draft.draft(unix, identity="a" * 64)["cmake"],
                         port_draft.draft(windows, identity="a" * 64)["cmake"])

    def test_two_programs_and_no_sources(self):
        source = make(self.root / "two", {"a.c": "int main(void) { return 0; }\n",
                                          "tool/b.c": "int main(void) { return 0; }\n"})
        draft = port_draft.draft(source)
        self.assertNotIn('"tool/b.c"', draft["cmake"])
        self.assertIn("several files define main()", " ".join(draft["notes"]))
        with self.assertRaisesRegex(ProjectError, "No C or C\\+\\+"):
            port_draft.draft(make(self.root / "empty", {"readme.txt": "x"}))

    def test_folder_names_cannot_inject_cmake(self):
        bad = "$ENV{HOME}" if os.name == "nt" else '$ENV{HOME}") message(x) ("'
        source = make(self.root / "q; message(y)", {
            "m.c": "int main(void) { return 0; }\n",
            f"{bad}/h.h": "\n",            # include folder
            f"art {bad}/picture": "x\n",   # data folder
        })
        cmake = port_draft.draft(source)["cmake"]
        self.assertNotIn("message(y)", cmake)
        self.assertNotIn('") message(x)', cmake.replace('\\"', ""))
        self.assertEqual(cmake.count("$ENV{HOME}"), cmake.count("\\$ENV{HOME}"))
        self.assertIn("\\$ENV{HOME}", cmake)

    def builds(self, name, files):
        return port_draft.find_vita_builds(make(self.root / name, files))

    def test_a_vita_build_is_found_at_the_top_and_in_subfolders(self):
        call = "vita_create_vpk(a.vpk ABCD00001 a.self)\n"
        own = "cmake_minimum_required(VERSION 3.16)\nproject(v C)\n" + call
        pc = "project(pc C)\n"
        cases = {
            "none": ({"CMakeLists.txt": pc}, ([], [])),
            "top": ({"CMakeLists.txt": call}, (["."], [])),
            "toml": ({"vita.toml": "\n"}, (["."], [])),
            "sub": ({"CMakeLists.txt": pc, "vita/CMakeLists.txt": own}, (["vita"], [])),
            "deep": ({"platform/psvita/CMakeLists.txt": own}, (["platform/psvita"], [])),
            "added": ({"CMakeLists.txt": pc + "add_subdirectory(vita)\n", "vita/CMakeLists.txt": call}, (["."], [])),
            "module": ({"CMakeLists.txt": pc + "if(VITA)\n  include(cmake/vita.cmake)\nendif()\n",
                        "cmake/vita.cmake": call}, (["."], [])),
            "sub_module": ({"vita/CMakeLists.txt": "project(v C)\ninclude(package.cmake)\n",
                            "vita/package.cmake": call}, (["vita"], [])),
            "sub_toml": ({"CMakeLists.txt": pc, "port/vita.toml": "\n", "port/CMakeLists.txt": own}, (["port"], [])),
            "two": ({"vita/CMakeLists.txt": own, "launcher/CMakeLists.txt": own}, (["launcher", "vita"], [])),
            "others": ({"CMakeLists.txt": pc, "third_party/x/CMakeLists.txt": own, "examples/y/CMakeLists.txt": own,
                        "tools.cmake": "function(vita_create_vpk name)\nendfunction()\n# vita_create_vpk(x)\n",
                        "unused.cmake": call}, ([], [])),
            "makefile": ({"CMakeLists.txt": pc, "vita/Makefile": "all:\n\tvita-pack-vpk a.vpk\n"},
                         ([], ["vita/Makefile"])),
        }
        for name, (files, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.builds(name, files), expected)

    def test_each_source_has_its_own_draft_folder(self):
        one, two = make(self.root / "a" / "game", {"m.c": "\n"}), make(self.root / "b" / "game", {"m.c": "\n"})
        self.assertEqual(port_draft.draft_folder(one), port_draft.draft_folder(str(one)))
        self.assertNotEqual(port_draft.draft_folder(one), port_draft.draft_folder(two))
        self.assertRegex(port_draft.draft_folder(one), r"^vita-port/game-[0-9a-f]{12}$")

    @unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
    def test_untouched_project_builds_and_keeps_the_edited_draft(self):
        source = make(self.root / "brick", GAME)
        store = ProjectStore()
        project = store.create(self.root / "project", "Draft")
        kept = port_draft.draft_folder(source)

        # Added before any draft exists: the first build must already package it.
        make(project.root / kept, {"add-data/extra.dat": "bring your own\n"})

        def build():
            job = self.finish(BuildJob(project.root, source))
            return job, job.outcome

        job, outcome = build()
        self.assertTrue(outcome["ok"], outcome["errors"])
        with zipfile.ZipFile(job.package_path) as package:
            self.assertIn("data/extra.dat", package.namelist())
            self.assertIn("data/levels/one", package.namelist())
        saved = project.root / kept / "CMakeLists.txt"
        self.assertTrue(saved.is_file())
        self.assertFalse((source / "CMakeLists.txt").exists(), "the source must not be written to")
        result = packaging.build_result({"name": "brick", "path": str(source)}, outcome, job.package_path)
        self.assertIn("Draft Vita build", [f["category"] for f in result["findings"]])

        edited = saved.read_text(encoding="utf-8") + "# mine\n"
        saved.write_text(edited, encoding="utf-8")
        job, second = build()
        self.assertTrue(second["ok"], second["errors"])
        with zipfile.ZipFile(job.package_path) as package:
            self.assertIn("data/extra.dat", package.namelist())
        self.assertIsNone(second["draft"])
        self.assertIsNotNone(second["overlay"])
        self.assertEqual(saved.read_text(encoding="utf-8"), edited)

    def finish(self, job):
        until = monotonic() + 300
        while monotonic() < until:
            job.outcome = job.poll()
            if job.outcome is not None:
                return job
            sleep(0.1)
        job.cancel()
        self.fail("build did not finish")

    def project(self):
        return ProjectStore().create(self.root / "project", "Draft")

    @staticmethod
    def title_in(package_path, title_id):
        with zipfile.ZipFile(package_path) as package:
            return title_id.encode() in package.read("sce_sys/param.sfo")

    @unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
    def test_a_different_game_does_not_reuse_the_saved_draft(self):
        alpha = make(self.root / "alpha", {"alpha.c": "int main(void) { return 0; }\n"})
        beta = make(self.root / "beta", {"beta.c": "int main(void) { return 0; }\n"})
        project = self.project()
        first = project.root / port_draft.draft_folder(alpha)
        make(first, {"add-data/alpha.dat": "only alpha\n"})
        job = self.finish(BuildJob(project.root, alpha))
        self.assertTrue(job.outcome["ok"], job.outcome["errors"])
        alpha_draft = (first / "CMakeLists.txt").read_text(encoding="utf-8")

        job = self.finish(BuildJob(project.root, beta))
        self.assertTrue(job.outcome["ok"], job.outcome["errors"])
        self.assertEqual(job.outcome["draft"]["name"], "beta")
        with zipfile.ZipFile(job.package_path) as package:
            self.assertNotIn("data/alpha.dat", package.namelist())
        self.assertIn('"beta.c"', (project.root / port_draft.draft_folder(beta) / "CMakeLists.txt").read_text())

        job = self.finish(BuildJob(project.root, alpha))  # switching back finds the first draft again
        self.assertTrue(job.outcome["ok"], job.outcome["errors"])
        self.assertIsNone(job.outcome["draft"])
        self.assertEqual((first / "CMakeLists.txt").read_text(encoding="utf-8"), alpha_draft)

    @unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
    def test_the_sources_own_vita_build_in_a_subfolder_is_built(self):
        def vita_list(title_id):
            return ('cmake_minimum_required(VERSION 3.16)\nproject(own C)\n'
                    'include("$ENV{VITASDK}/share/vita.cmake" REQUIRED)\n'
                    "add_executable(own ../src/main.c)\ntarget_link_libraries(own SceLibKernel_stub)\n"
                    "vita_create_self(own.self own)\n"
                    f"vita_create_vpk(own.vpk {title_id} own.self VERSION 01.00 NAME own)\n")

        source = make(self.root / "own", {
            "CMakeLists.txt": "cmake_minimum_required(VERSION 3.16)\nproject(pc C)\nadd_executable(pc src/main.c)\n",
            "src/main.c": "int main(void) { return 0; }\n",
            "vita/CMakeLists.txt": vita_list("VFTE00903"),
        })
        project = self.project()
        job = self.finish(BuildJob(project.root, source))
        self.assertTrue(job.outcome["ok"], job.outcome["errors"])
        self.assertIsNone(job.outcome["draft"])
        self.assertEqual(job.outcome["build_folder"], "vita")
        self.assertTrue(self.title_in(job.package_path, "VFTE00903"))
        self.assertFalse((project.root / port_draft.draft_folder(source)).exists())

        # A second one is not guessed at, and the choice can be made without touching the source.
        make(source, {"other/CMakeLists.txt": vita_list("VFTE00904")})
        job = self.finish(BuildJob(project.root, source))
        self.assertFalse(job.outcome["ok"])
        self.assertIn("several folders (other, vita)", job.outcome["errors"][0]["message"])
        make(project.root / port_draft.draft_folder(source), {"vita.toml": '[project]\nsource_dir = "vita"\n'})
        job = self.finish(BuildJob(project.root, source))
        self.assertTrue(job.outcome["ok"], job.outcome["errors"])
        self.assertTrue(self.title_in(job.package_path, "VFTE00903"))


SDL_GAME = {
    "main.c": "#include <SDL.h>\n#include \"game.h\"\n"
              "int main(int argc, char **argv) {\n"
              "    SDL_Window *w = SDL_CreateWindow(\"g\", 0, 0, 320, 200, 0);\n"
              "    SDL_Renderer *r = SDL_CreateRenderer(w, -1, 0);\n"
              "    SDL_Event e;\n"
              "    while (SDL_PollEvent(&e)) if (e.type == SDL_KEYDOWN) break;\n"
              "    SDL_RenderPresent(r);\n"
              "    (void)argc; (void)argv;\n"
              "    return 0;\n}\n",
    "game.h": "\n",
}
ADDED = "vitaforge-draft"


class DraftScreenAndButtonTests(unittest.TestCase):
    """What a draft adds, without changing the game's code, for the screen and the buttons."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def draft(self, files, name="game"):
        return port_draft.draft(make(self.root / name, files), folder="vita-port/game-1")

    @staticmethod
    def settings(draft):
        values = {}
        for line in draft["files"][f"{ADDED}/settings.txt"].splitlines():
            if line and not line.startswith("#"):
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip()
        return values

    def test_a_window_and_keyboard_game_gets_both_with_beginner_defaults(self):
        draft = self.draft(SDL_GAME)
        self.assertEqual(sorted(draft["files"]), [f"{ADDED}/{name}" for name in (
            "settings.txt", "vitaforge_args.c", "vitaforge_draft.c", "vitaforge_draft.h", "vitaforge_files.c",
            "vitaforge_files.h", "vitaforge_frames.c", "vitaforge_frames.h", "vitaforge_heap.c", "vitaforge_unix.c")])
        values = self.settings(draft)
        self.assertEqual((values["screen"], values["controls"]), ("fit", "keys"))
        self.assertEqual({k: values[k] for k in ("up", "stick left", "cross", "circle", "start")},
                         {"up": "Up", "stick left": "Left", "cross": "Space", "circle": "Escape", "start": "Return"})
        cmake = draft["cmake"]
        # The added code is its own library, so the header that renames SDL calls reaches only the game.
        self.assertIn(f"add_library(vitaforge_draft STATIC \"${{CMAKE_SOURCE_DIR}}/{ADDED}/vitaforge_draft.c\"\n"
                      f"  \"${{CMAKE_SOURCE_DIR}}/{ADDED}/vitaforge_frames.c\")", cmake)
        self.assertIn(f"\"--include=${{CMAKE_SOURCE_DIR}}/{ADDED}/vitaforge_draft.h\"", cmake)
        self.assertIn(f"{ADDED}/settings.txt\" vitaforge-settings.txt", cmake)
        notes = draft["notes"]
        screen = next(n for n in notes[:4] if n.startswith("Screen:"))  # the report shows only the first few
        buttons = next(n for n in notes[:4] if n.startswith("Buttons:"))
        self.assertIn(f"vita-port/game-1/{ADDED}/settings.txt", screen + buttons)
        self.assertIn("Cross", buttons)
        self.assertNotIn("screen size are unchanged", " ".join(notes))

    def test_a_game_with_sdl_controller_support_keeps_it(self):
        files = dict(SDL_GAME, **{"pad.c": "#include <SDL.h>\nvoid p(void) { SDL_GameControllerOpen(0); }\n"})
        draft = self.draft(files)
        self.assertEqual(self.settings(draft)["controls"], "off")
        self.assertIn("own controller support", " ".join(draft["notes"][:4]))

    def test_raw_joystick_code_is_replaced_by_keys_and_says_so(self):
        files = dict(SDL_GAME, **{"joy.c": "#include <SDL.h>\nvoid j(void) { SDL_JoystickOpen(0); }\n"})
        draft = self.draft(files)
        self.assertEqual(self.settings(draft)["controls"], "keys")
        self.assertIn("joystick", next(n for n in draft["notes"] if n.startswith("Buttons:")))

    def test_a_game_that_does_not_read_keys_gets_none(self):
        files = {"main.c": "#include <SDL.h>\nint main(int c, char **v) { SDL_CreateRenderer(0, -1, 0); return 0; }\n"
                           "/* SDL_KEYDOWN is only mentioned here */\n"}
        draft = self.draft(files)
        self.assertEqual(self.settings(draft)["controls"], "off")
        self.assertIn("does not appear to read the keyboard", " ".join(draft["notes"][:4]))

    def test_no_screen_or_button_code_is_added_where_neither_applies(self):
        for name, files in (("plain", {"m.c": "int main(void) { return 0; }\n"}),
                            ("surface", {"m.c": "#include <SDL.h>\nint main(int c, char **v) { return 0; }\n"})):
            with self.subTest(name):
                draft = self.draft(files, name)
                self.assertNotIn(f"{ADDED}/vitaforge_draft.c", draft["files"])
                self.assertNotIn("vitaforge_draft", draft["cmake"])
                self.assertNotIn("screen =", draft["files"][f"{ADDED}/settings.txt"])

    def test_a_regenerated_draft_does_not_build_the_added_code_as_the_games(self):
        files = dict(SDL_GAME, **{f"{ADDED}/vitaforge_draft.c": "#include <SDL.h>\nint x;\n",
                                  f"{ADDED}/settings.txt": "screen = fit\n"})
        cmake = self.draft(files)["cmake"]
        sources = cmake[cmake.index("add_executable(game"):].split(")")[0]
        self.assertNotIn("vitaforge", sources)
        self.assertNotIn(f"data/{ADDED}", cmake)

    def test_saving_a_regenerated_draft_refreshes_its_code_but_not_the_settings(self):
        source = make(self.root / "game", SDL_GAME)
        job = BuildJob.__new__(BuildJob)  # only the step that saves a finished build's files
        job.project_root, job.source, job.files, job.package_path = self.root / "project", source, {}, None
        job.output = make(self.root / "job", {
            "draft-CMakeLists.txt": "new build file\n",
            f"draft-files/{ADDED}/vitaforge_draft.c": "new code\n",
            f"draft-files/{ADDED}/vitaforge_draft.h": "new header\n",
            f"draft-files/{ADDED}/settings.txt": "new settings\n",
        }) / "outcome.json"
        kept = make(job.project_root / port_draft.draft_folder(source), {
            f"{ADDED}/vitaforge_draft.c": "old code\n",
            f"{ADDED}/vitaforge_draft.h": "old header\n",
            f"{ADDED}/settings.txt": "my settings\n",
        })
        job.collect()
        read = lambda name: (kept / name).read_text(encoding="utf-8")
        self.assertEqual(read("CMakeLists.txt"), "new build file\n")
        self.assertEqual(read(f"{ADDED}/vitaforge_draft.c"), "new code\n")
        self.assertEqual(read(f"{ADDED}/vitaforge_draft.h"), "new header\n")
        self.assertEqual(read(f"{ADDED}/settings.txt"), "my settings\n")

    def finish(self, job):
        until = monotonic() + 300
        while monotonic() < until:
            job.outcome = job.poll()
            if job.outcome is not None:
                return job
            sleep(0.1)
        job.cancel()
        self.fail("build did not finish")

    @unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
    def test_building_a_saved_draft_checks_where_it_points(self):
        source = make(self.root / "game", {"main.c": "int main(void) { return 0; }\n"})
        project = ProjectStore().create(self.root / "project", "Draft")
        kept = project.root / port_draft.draft_folder(source)
        self.finish(BuildJob(project.root, source))
        build_file = kept / "CMakeLists.txt"
        self.assertEqual(port_draft.shared_paths(build_file.read_text(encoding="utf-8")), [])
        build_file.write_text(build_file.read_text(encoding="utf-8")
                              + 'add_compile_definitions("GAME_DATA=\\"ux0:data/brick/\\"")\n', encoding="utf-8")
        job = self.finish(BuildJob(project.root, source))
        self.assertEqual(job.outcome["shared_paths"], ["ux0:data/brick/"])

    @unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
    def test_every_renamed_call_builds_and_edited_settings_are_kept(self):
        calls = (
            "#include <SDL.h>\n"
            "void use(SDL_Window *w, SDL_Renderer *r, SDL_Event *e) {\n"
            "    int a, b;\n"
            "    SDL_CreateWindowAndRenderer(320, 200, 0, &w, &r);\n"
            "    r = SDL_CreateRenderer(w, -1, 0);\n"
            "    SDL_SetRenderTarget(r, SDL_GetRenderTarget(r));\n"
            "    SDL_RenderSetLogicalSize(r, 1, 1); SDL_RenderGetLogicalSize(r, &a, &b);\n"
            "    SDL_SetWindowSize(w, 1, 1); SDL_SetWindowFullscreen(w, 0); SDL_GetMouseState(&a, &b);\n"
            "    SDL_PollEvent(e); SDL_WaitEvent(e); SDL_WaitEventTimeout(e, 1); SDL_PumpEvents();\n"
            "    if (SDL_QuitRequested() || SDL_NumJoysticks()) SDL_JoystickOpen(0);\n"
            "    if (SDL_IsGameController(0)) SDL_GameControllerOpen(0);\n"
            "    SDL_RenderPresent(r); SDL_DestroyRenderer(r); SDL_DestroyWindow(w);\n"
            "}\n")
        source = make(self.root / "calls", {
            "main.cpp": "#include <SDL.h>\nextern \"C\" void use(SDL_Window *, SDL_Renderer *, SDL_Event *);\n"
                        "int main(int argc, char **argv) {\n"
                        "    if (argc > 9) { SDL_Event e; use(0, 0, &e); SDL_PollEvent(&e); (void)(e.type == SDL_KEYUP); }\n"
                        "    (void)argv; return 0;\n}\n",
            "calls.c": calls})
        project = ProjectStore().create(self.root / "project", "Draft")
        kept = project.root / port_draft.draft_folder(source)

        job = self.finish(BuildJob(project.root, source))
        self.assertTrue(job.outcome["ok"], job.outcome["errors"])
        settings = kept / ADDED / "settings.txt"
        self.assertTrue((kept / ADDED / "vitaforge_draft.c").is_file())
        self.assertFalse((source / ADDED).exists(), "the source must not be written to")
        with zipfile.ZipFile(job.package_path) as package:
            self.assertEqual(package.read("vitaforge-settings.txt"), settings.read_bytes())

        settings.write_text("screen = off\n# mine\n", encoding="utf-8")
        code, header = kept / ADDED / "vitaforge_draft.c", kept / ADDED / "vitaforge_draft.h"
        current = (code.read_text(encoding="utf-8"), header.read_text(encoding="utf-8"))
        for regenerate in (False, True):
            if regenerate:  # deleting the build file gets fresh code, and keeps the settings
                (kept / "CMakeLists.txt").unlink()
                code.write_text("#error an old copy of the added code\n", encoding="utf-8")
                header.write_text("#error an old copy of the added header\n", encoding="utf-8")
            job = self.finish(BuildJob(project.root, source))
            self.assertTrue(job.outcome["ok"], job.outcome["errors"])
            with zipfile.ZipFile(job.package_path) as package:
                self.assertIn(b"# mine", package.read("vitaforge-settings.txt"))
            self.assertIn("# mine", settings.read_text(encoding="utf-8"))
            self.assertEqual((code.read_text(encoding="utf-8"), header.read_text(encoding="utf-8")), current)


if __name__ == "__main__":
    unittest.main()
