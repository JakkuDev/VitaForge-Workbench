"""What a draft fills in so that a PC game builds and starts without hand fixes."""
import os
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from vitaforge.builder import linux_build
from vita_porter import build as porter_build
from vita_porter import scan
from vitaforge.core import packaging, port_draft

GCC = shutil.which("gcc") if os.name != "nt" else None
ADDED = "vitaforge-draft"


def make(root: Path, files: dict) -> Path:
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, encoding="utf-8")
    return root


class GapTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.sdk = make(self.root / "sdk", {f"arm-vita-eabi/include/{name}": "" for name in (
            "SDL2/SDL.h", "SDL2/SDL_image.h", "string.h", "sys/stat.h", "c++/15.2.0/vector")})

    def draft(self, files: dict, name: str = "game") -> dict:
        return port_draft.draft(make(self.root / name, files), sdk=self.sdk)


class HeaderTests(GapTests):
    def test_a_header_named_with_other_capitals_leads_to_the_real_one(self):
        cmake = self.draft({"main.c": '#include <sdl.h>\n#include "Engine/World.h"\n#include <String.h>\nint main() {}\n',
                            "engine/world.h": ""})["cmake"]
        self.assertIn('/sdl.h" "#include \\"$ENV{VITASDK}/arm-vita-eabi/include/SDL2/SDL.h\\"\\n")', cmake)
        self.assertIn('/Engine/World.h" "#include \\"${CMAKE_SOURCE_DIR}/engine/world.h\\"\\n")', cmake)
        self.assertIn('/String.h" "#include \\"$ENV{VITASDK}/arm-vita-eabi/include/string.h\\"\\n")', cmake)
        self.assertIn(" SDL2main", cmake, "sdl.h alone must still link SDL2")

    def test_headers_that_are_found_are_left_alone(self):
        draft = self.draft({"src/main.c": '#include <SDL.h>\n#include <vector>\n#include "a.h"\n#include <SDL2/SDL_image.h>\n'
                                          '#include "../inc/b.h"\n#include "nowhere.h"\nint main() {}\n',
                            "src/a.h": "", "inc/b.h": ""})
        self.assertNotIn("VFD_HEADERS", draft["cmake"])
        self.assertNotIn("capitals", " ".join(draft["notes"]))

    def test_a_name_that_could_mean_two_files_is_not_guessed(self):
        draft = self.draft({"a/x.c": '#include "util.h"\nint main() {}\n', "b/y.c": '#include "util.h"\n',
                            "a/Util.h": "", "b/Util.h": "", "c/Tool.h": "", "c/tool.H": ""})
        self.assertNotIn("/util.h\"", draft["cmake"])

    def test_header_names_cannot_inject_cmake(self):
        draft = self.draft({"main.c": '#include "x$ENV{HOME}.h"\n#include "../../Up.h"\n#include "/etc/Passwd.h"\n'
                                      '#include "a;b.h"\nint main() {}\n', "a;B.h": "", "up.h": ""})
        self.assertNotIn("VFD_HEADERS", draft["cmake"])

    def test_folder_names_cannot_inject_cmake(self):
        hostile = ["a${HOME}"] + ([] if os.name == "nt" else ['a") #b', "a\\b"])  # ; and line breaks are left out sooner
        for number, folder in enumerate(hostile):
            draft = self.draft({f"{folder}/main.c": '#include "up.h"\n#include "table.c"\nint main() {}\n',
                                f"{folder}/Up.h": "", f"{folder}/Table.c": ""}, f"game{number}")
            self.assertNotIn("VFD_HEADERS", draft["cmake"], folder)
        self.assertIn('${CMAKE_SOURCE_DIR}/my game/Up.h', self.draft(
            {"my game/main.c": '#include "up.h"\nint main() {}\n', "my game/Up.h": ""})["cmake"])

    def test_an_included_c_file_in_other_capitals_is_found(self):
        cmake = self.draft({"main.c": '#include "table.c"\nint main() {}\n', "Table.c": "int t[1];\n"})["cmake"]
        self.assertIn('/table.c" "#include \\"${CMAKE_SOURCE_DIR}/Table.c\\"\\n")', cmake)
        self.assertNotIn('  "Table.c"', cmake)

    def test_a_missing_tinyxml_is_supplied(self):
        draft = self.draft({"main.cpp": '#include "TinyXML/tinyxml.h"\nint main() {}\n'})
        self.assertIn(f'"{ADDED}/libraries/tinyxml/tinyxmlparser.cpp"', draft["cmake"])
        self.assertIn("/TinyXML/tinyxml.h", draft["cmake"])
        self.assertIn(f"{ADDED}/libraries/tinyxml/tinyxml.h", draft["files"])
        self.assertIn("leaves out TinyXML", " ".join(draft["notes"]))

    def test_a_game_with_its_own_tinyxml_keeps_it(self):
        draft = self.draft({"main.cpp": '#include "tinyxml.h"\nint main() {}\n', "lib/tinyxml.h": "", "lib/tinyxml.cpp": ""})
        self.assertNotIn("libraries/tinyxml", draft["cmake"])

    def test_c_files_that_others_include_are_not_built_twice(self):
        cmake = self.draft({"main.c": '#include "table.c"\nint main() {}\n', "table.c": "int t[1];\n", "other.c": ""})["cmake"]
        self.assertNotIn('"table.c"', cmake)
        self.assertIn('"other.c"', cmake)

    def test_standard_headers_are_added_only_where_used_and_not_asked_for(self):
        cmake = self.draft({"main.cpp": "int main() { std::sort(a, b); }\n", "b.cpp": "#include <algorithm>\nstd::sort(a, b);\n",
                            "c.c": "memcpy(a, b, 1);\n"})["cmake"]
        self.assertIn('  "main.cpp"\n  PROPERTIES COMPILE_OPTIONS "-include;algorithm")', cmake)
        self.assertEqual(cmake.count("PROPERTIES COMPILE_OPTIONS"), 1)

    def test_a_configure_scripts_config_h_is_written_from_what_the_code_asks(self):
        files = {"main.c": '#ifdef HAVE_CONFIG_H\n#include "config.h"\n#endif\n#if HAVE_SYS_STAT_H && HAVE_NOT_HERE_H\n#endif\n'
                           "#ifdef HAVE_STRLCPY\n#endif\nint main() {}\n",
                 "configure.ac": 'AC_INIT([My "Game"],[1.2])\n'}
        cmake = self.draft(files)["cmake"]
        self.assertIn('"HAVE_CONFIG_H"', cmake)
        self.assertIn("#define HAVE_SYS_STAT_H 1", cmake)
        self.assertNotIn("HAVE_NOT_HERE_H", cmake)
        self.assertIn("foreach(check HAVE_STRLCPY)", cmake)
        (self.root / "game" / "config.h").write_text("", encoding="utf-8")
        self.assertNotIn("vitaforge-headers", port_draft.draft(self.root / "game", sdk=self.sdk)["cmake"])


class MessageTests(GapTests):
    def shown(self, notes, ok=True):
        outcome = {"ok": ok, "stage": "compile", "draft": {"title_id": "VFDA00001", "sources": 1, "notes": notes}}
        findings = packaging.build_result({}, outcome, "game.vpk" if ok else None)["findings"]
        return {item["category"]: item for item in findings}

    def test_every_note_says_what_it_is_about(self):
        notes = self.draft({"main.c": '#include <SDL.h>\n#include <windows.h>\n#include <GL/gl.h>\n#include "table.c"\n'
                                      '#include "tinyxml.h"\nconst char *p = "ux0:data/x";\nint main() { SDL_CreateRenderer(); }\n',
                            "table.c": "", "tool.c": "int main() {}\n", "Makefile": "CFLAGS = -DX=1\n", "gfx/a.png": "",
                            "tests_saves/a": "", "tests/t.c": ""})["notes"]
        self.assertGreater(len(notes), 10)
        for note in notes:
            self.assertIn(note.partition(": ")[0], port_draft.NOTE_TOPICS, note)

    def test_the_result_shows_one_entry_for_each_subject_and_checks_first(self):
        shown = self.shown(["Screen: a.", "Left out: b.", "Save folders to check: c.", "Left out: d.", "an older note: e."])
        self.assertEqual(list(shown)[1:6], ["Save folders to check", "Screen", "Left out", "Draft note", "Package built"])
        self.assertEqual(shown["Left out"]["message"], "B.\nD.")
        self.assertEqual(shown["Save folders to check"]["severity"], "warning")
        self.assertEqual(shown["Draft note"]["message"], "An older note: e.")

    def test_what_to_do_when_the_build_stops_is_shown_only_then(self):
        notes = self.draft({"main.c": "#include <windows.h>\nint x;\n"})["notes"]
        self.assertNotIn("If the build stopped", self.shown(notes))
        self.assertIn("needs a Vita version", self.shown(notes, ok=False)["If the build stopped"]["message"])


class StartAndDataTests(GapTests):
    WINDOWED = ('#include <SDL.h>\nint main(int argc, char **argv) {\n  if (!strcmp(argv[1], "%s")) full = 0;\n'
                "  SDL_CreateWindow(0, 0, 0, 1, 1, SDL_WINDOW_FULLSCREEN); SDL_CreateRenderer(w, 0, 0); }\n")

    def test_a_game_that_can_start_in_a_window_does(self):
        for option in ("windowed", "--windowed"):
            settings = self.draft({"main.c": self.WINDOWED % option}, option)["files"][f"{ADDED}/settings.txt"]
            self.assertIn(f"\narguments = {option}\n", settings)
        for other in (self.WINDOWED % "fast", 'const char *mode = "windowed";\n' + self.WINDOWED % "fast"):
            settings = self.draft({"main.c": other}, "other")["files"][f"{ADDED}/settings.txt"]
            self.assertIn("\narguments =\n", settings)

    def test_folders_packaged_under_another_name_are_listed_for_the_game(self):
        mark, written = ("'", "\\047") if os.name == "nt" else ('"', "\\042")  # Windows has no names with a double quote
        files = self.draft({"main.c": "int main() {}\n", "assets/a.png": "", "src/x.c": "", f"src/lev{mark}els/one": "",
                            "gfx/b.png": ""})["files"]
        listed = files[f"{ADDED}/vitaforge_packaged.c"]
        self.assertIn('"assets", "data"', listed)
        self.assertIn(f'"src/lev{written}els", "data/lev{written}els"', listed)
        self.assertNotIn("gfx", listed)
        self.assertNotIn(f"{ADDED}/vitaforge_packaged.c", self.draft({"main.c": "int main() {}\n", "gfx/b.png": ""}, "plain")["files"])

    def test_test_data_is_left_out_and_said(self):
        draft = self.draft({"main.c": "int main() {}\n", "_test_saves/a.sav": "", "gfx/b.png": "", "latest/c": "", "contest/d": ""})
        self.assertNotIn("_test_saves", draft["cmake"])
        self.assertIn('"data/latest"', draft["cmake"])
        self.assertIn('"data/contest"', draft["cmake"])
        self.assertIn("test data: _test_saves", " ".join(draft["notes"]))

    def test_the_home_screen_name_comes_from_the_menu_entry_or_drops_the_version(self):
        self.assertEqual(self.draft({"main.c": "int main() {}\n"}, "my-game-1.0.2")["name"], "my-game")
        named = self.draft({"main.c": "int main() {}\n", "x.desktop": "[Desktop Entry]\nName=My Game\nIcon=z\n"}, "mygame-1.0")
        self.assertEqual(named["name"], "My Game")
        self.assertIn('NAME "My Game"', named["cmake"])
        self.assertIn("ux0:data/mygame-10-draft-", named["cmake"], "the save folder keeps the name earlier drafts used")
        self.assertEqual(self.draft({"main.c": "int main() {}\n"}, "level42")["name"], "level42")

    @unittest.skipUnless(GCC, "needs gcc on Linux")
    def test_the_game_finds_its_data_options_and_home(self):
        package, own = self.root / "package", self.root / "own"
        make(package, {"data/gfx/a.txt": "gfx", "data/pic.txt": "assets", "data/levels/one": "level", "root.txt": "root",
                       "settings.txt": "memory = 1\n arguments = windowed \"two words\" -x=1 # a note\n"})
        make(self.root, {"packaged.c": port_draft._packaged_names({"assets": "data", "src/levels": "data/levels"}), "game.c": r'''
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#define CHECK(x) do { if (!(x)) { printf("line %d: %s\n", __LINE__, #x); return 1; } } while (0)
static int holds(const char *path, const char *text) {
    char got[32] = "";
    FILE *file = fopen(path, "r");
    if (!file) return 0;
    fgets(got, sizeof got, file);
    fclose(file);
    return !strcmp(got, text);
}
int main(int argc, char **argv) {
    struct stat status;
    CHECK(argc == 4 && !argv[4]);
    CHECK(!strcmp(argv[1], "windowed") && !strcmp(argv[2], "two words") && !strcmp(argv[3], "-x=1"));
    CHECK(holds("gfx/a.txt", "gfx") && holds("./data/gfx/a.txt", "gfx") && holds("root.txt", "root"));
    CHECK(holds("assets/pic.txt", "assets") && holds("src/levels/one", "level") && holds("levels/one", "level"));
    CHECK(!fopen("gfx/none.txt", "r") && !fopen("assetspic.txt", "r"));
    CHECK(!stat("gfx", &status) && S_ISDIR(status.st_mode) && !access("assets/pic.txt", R_OK));
    DIR *folder = opendir("src/levels");
    CHECK(folder);
    closedir(folder);
    FILE *file = fopen("gfx/a.txt", "a"); /* a packaged file that is added to is copied first */
    CHECK(file && fputs("+", file) >= 0 && !fclose(file) && holds("gfx/a.txt", "gfx+"));
    CHECK(!remove("assets/pic.txt") && access("assets/pic.txt", F_OK));
    CHECK(!chdir("gfx") && holds("../levels/one", "level"));
    CHECK(!stat(getenv("HOME"), &status) && S_ISDIR(status.st_mode));
    return 0;
}
'''})
        built = subprocess.run(
            [GCC, "-std=gnu11", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-Werror", "-Wno-unused-result", f"-I{port_draft.RUNTIME}",
             f'-DVFD_PACKAGE_ROOT="{package}"', f'-DVFD_OWN_ROOT="{own}"', '-DVFD_SETTINGS_PATH="settings.txt"',
             str(self.root / "game.c"), str(self.root / "packaged.c"),
             *[str(port_draft.RUNTIME / f"vitaforge_{name}.c") for name in ("files", "args", "unix")],
             *port_draft.wrap_options(False), "-Wl,--wrap=main", "-o", str(self.root / "run")], capture_output=True, text=True)
        self.assertEqual(built.returncode, 0, built.stderr)
        environment = {key: value for key, value in os.environ.items() if key != "HOME"}
        ran = subprocess.run([str(self.root / "run")], cwd=package, capture_output=True, text=True, env=environment, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
        self.assertEqual((package / "data/gfx/a.txt").read_text(), "gfx")
        self.assertEqual((own / "saved/gfx/a.txt").read_text(), "gfx+")
        self.assertTrue((own / "home").is_dir())


class MessageTests(unittest.TestCase):
    def test_a_cmake_message_is_shown_not_its_label(self):
        log = "CMake Error at CMakeLists.txt:81 (message):\n  The game needs libraries that are\n  not there: x.\n\n\n-- Configuring\n"
        self.assertEqual(porter_build.parse_errors(log)[0][0]["message"], "The game needs libraries that are not there: x.")

    def test_missing_headers_are_explained(self):
        def hint(header, kept=None):
            return packaging._hint([{"message": f"{header}: No such file or directory"}], kept)
        self.assertIn("the package sdl2_ttf", hint("SDL_ttf.h"))
        self.assertIn("Pango, which is not available on the Vita", hint("pango/pango-break.h"))
        self.assertIn("vita-port/game/Foo/foo.h exists", hint("Foo/foo.h", "vita-port/game"))
        self.assertNotIn("exists", hint("../foo.h", "vita-port/game"))
        self.assertNotIn("exists", hint("foo.h"))

    def test_lower_case_sdl_is_seen_by_check_files(self):
        found = scan.match_deps({"sdl.h": {"a.c"}, "sdl_mixer.h": {"a.c"}}, {})
        self.assertEqual({entry["id"] for entry in found}, {"sdl2", "sdl2_mixer"})

    def test_memory_is_lowered_only_when_the_program_leaves_no_room(self):
        with tempfile.TemporaryDirectory() as folder:
            root = make(Path(folder), {"CMakeLists.txt": "VFD_HEAP_LIMIT"})
            segment = lambda size: (1).to_bytes(4, "little") + bytes(16) + size.to_bytes(4, "little") + bytes(8)
            for size, expected in ((3 << 20, None), (68 << 20, (172, 68)), (250 << 20, None)):
                header = bytearray(b"\x7fELF\x01".ljust(52, b"\0"))
                header[28], header[42], header[44] = 52, 32, 1
                (root / "game").write_bytes(bytes(header) + segment(size))
                self.assertEqual(linux_build.memory_limit(root, root / "game"), expected)
            make(root, {f"{ADDED}/settings.txt": "memory = 100\n"})
            (root / "game").write_bytes(bytes(header) + segment(68 << 20))
            self.assertIsNone(linux_build.memory_limit(root, root / "game"))


class OldDraftTests(GapTests):
    def test_a_draft_from_before_home_screen_pictures_gets_them_in_the_copy_that_is_built(self):
        new = self.draft({"main.c": "int main(void) { return 0; }\n"})["cmake"]
        lines = "\n".join(port_draft.PICTURE_LINES) + "\n"
        self.assertIn(lines, new)
        old = new.replace(lines, "")
        project = make(self.root / "copy", {"CMakeLists.txt": old})
        self.assertIn("a plain tile", linux_build.add_home_screen(project, "space", "vita-port/space")[0])
        self.assertEqual((project / "CMakeLists.txt").read_text(encoding="utf-8"), new)
        self.assertTrue((project / "sce_sys/icon0.png").is_file())

    def test_other_build_files_are_left_alone(self):
        new = self.draft({"main.c": "int main(void) { return 0; }\n"})["cmake"]
        old = new.replace("\n".join(port_draft.PICTURE_LINES) + "\n", "")
        for text in (new, "", old.replace("  ${added_data}\n", ""), old.replace("(game\n", "(other\n"),
                     old.replace("  ${added_data}", "  FILE mine.png sce_sys/icon0.png\n  ${added_data}")):
            self.assertEqual(port_draft.with_pictures(text), text)


@unittest.skipUnless(linux_build.find_sdk() and shutil.which("cmake"), "needs VitaSDK")
class RealBuildTests(GapTests):
    def test_a_game_with_every_gap_builds(self):
        source = make(self.root / "gaps-1.0", {
            "configure.ac": "AC_INIT([gaps],[1.0])\n",
            "main.cpp": '#include "config.h"\n#include "TinyXML/tinyxml.h"\n#include <String.H>\n#include "Sub/Thing.h"\n#include <pwd.h>\n'
                        "#include <unistd.h>\n#ifndef HAVE_STRLCPY\n#error strlcpy\n#endif\n#ifndef HAVE_UNISTD_H\n#error unistd\n#endif\n"
                        "#ifdef HAVE_NO_SUCH_CALL\n#error made up\n#endif\n"
                        "int main() { int v[2] = {2, 1}; std::sort(v, v + 2); TiXmlDocument d(getpwuid(getuid())->pw_dir);\n"
                        "  return d.LoadFile() + thing(); }\n".replace("String.H", "String.h"),
            "sub/thing.h": '#include "thing.c"\n', "sub/thing.c": "static int thing() { return 0; }\n", "assets/a.txt": "a\n"})
        out = self.root / "out"
        out.mkdir()
        outcome = linux_build.run(source, out, may_draft=True)
        self.assertTrue(outcome["ok"], outcome["errors"])
        with zipfile.ZipFile(out / "package.vpk") as package:
            names = set(package.namelist())
        self.assertLessEqual({"sce_sys/icon0.png", "sce_sys/pic0.png", "sce_sys/livearea/contents/bg0.png", "data/a.txt",
                              "sce_sys/livearea/contents/startup.png", "sce_sys/livearea/contents/template.xml"}, names)
        self.assertIn("a plain tile", outcome["home_screen"][0])


if __name__ == "__main__":
    unittest.main()
