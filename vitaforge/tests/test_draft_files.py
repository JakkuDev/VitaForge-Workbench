"""What a draft adds, without changing the game's code, so that saves, memory and messages work on the Vita."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from vitaforge.builder import linux_build
from vitaforge.core import port_draft

STAND_INS = Path(__file__).resolve().parent / "draft_runtime"
GCC = shutil.which("gcc") if os.name != "nt" else None
ADDED = "vitaforge-draft"
PACKAGED = {"settings.cfg": "packaged\n", "history.txt": "one\n", "data/level.txt": "level\n",
            "data/intro.txt": "intro\n", "save/slot0.sav": "empty\n"}
PLAIN_GAME = {"main.c": "#include <stdio.h>\nint main(void) { return fopen(\"a\", \"w\") == 0; }\n"}
SDL_GAME = {"main.c": "#include <SDL.h>\nint main(int c, char **v) { SDL_Quit(); return 0; }\n"}


def make(root: Path, files: dict) -> Path:
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(content, encoding="utf-8")
    return root


def tree(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8") if p.is_file() else None
            for p in sorted(root.rglob("*"))}


@unittest.skipUnless(GCC, "needs gcc on Linux")
class SavedFilesTests(unittest.TestCase):
    """The redirect itself, run on the PC: folders stand in for app0: and the draft's own folder."""

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name).resolve()
        cls.package, cls.own, cls.other = cls.root / "package", cls.root / "data" / "own", cls.root / "other"
        cls.harness = cls.root / "harness"
        cls.compile(cls.harness)

    @classmethod
    def compile(cls, harness, *flags, sdl=False):
        built = subprocess.run(
            [GCC, "-std=gnu11", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-Werror", f"-I{port_draft.RUNTIME}",
             f'-DVFD_PACKAGE_ROOT="{cls.package}"', f'-DVFD_OWN_ROOT="{cls.own}"', *flags,
             str(STAND_INS / "files_harness.c"), str(port_draft.RUNTIME / "vitaforge_files.c"),
             *port_draft.wrap_options(sdl), "-o", str(harness)],
            capture_output=True, text=True)
        if built.returncode:
            raise AssertionError(built.stderr)

    def setUp(self):
        for folder in (self.package, self.own.parent, self.other):
            shutil.rmtree(folder, ignore_errors=True)
        make(self.package, PACKAGED)
        self.own.parent.mkdir()  # ux0:data is always there; the draft's folder is not
        self.other.mkdir()
        self.packaged = tree(self.package)

    def run_game(self, *scenario, harness=None):
        ran = subprocess.run([str(harness or self.harness), *scenario], cwd=self.package, capture_output=True,
                             text=True, timeout=30)
        self.assertEqual(ran.returncode, 0, f"{scenario[0]}: {ran.stdout}{ran.stderr}")
        self.assertEqual(tree(self.package), self.packaged, "the packaged files must never change")
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.is_dir()), ["data", "other", "package"])
        self.assertLessEqual({p.name for p in self.own.parent.iterdir()}, {"own"}, "another folder was written")

    def test_writes_go_to_the_drafts_folder_and_are_found_again(self):
        self.run_game("write")
        self.assertEqual((self.own / "saved" / "settings.cfg").read_text(), "mine\n")
        self.run_game("again")

    def test_appending_and_updating_start_from_the_packaged_file(self):
        self.run_game("append")

    def test_folders_can_be_made_and_listings_hold_both(self):
        self.run_game("folders")

    def test_deleted_files_stay_deleted(self):
        self.run_game("delete")
        self.run_game("still-deleted")

    def test_renaming_including_over_a_packaged_file(self):
        self.run_game("rename")

    def test_low_level_calls(self):
        self.run_game("low-level")

    def test_the_current_folder_can_change(self):
        self.run_game("chdir")

    def test_emptying_a_packaged_file_without_asking_to_create_it(self):
        self.run_game("empty")

    def test_nothing_can_climb_out_of_the_games_folder(self):
        self.run_game("climb")

    def test_a_leading_slash_means_the_games_folder_as_on_the_vita(self):
        harness = self.root / "harness-rooted"
        self.compile(harness, "-DVFD_SLASH_IS_PACKAGE=1")
        self.run_game("rooted", harness=harness)
        self.assertEqual((self.own / "saved" / "rooted.cfg").read_text(), "r")

    def test_sdls_preference_folder_is_inside_the_drafts_own(self):
        harness = self.root / "harness-sdl"
        self.compile(harness, "-DVFD_SDL", f"-I{STAND_INS}", sdl=True)
        self.run_game("pref", harness=harness)

    def test_full_paths_elsewhere_are_left_alone(self):
        self.run_game("elsewhere", str(self.other))
        self.assertEqual(tree(self.other), {"a": "again"})

    def test_reading_alone_creates_nothing(self):
        ran = subprocess.run([str(self.harness), "again"], cwd=self.package, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 1, "nothing was saved, so the saved texts are not there")
        self.assertFalse(self.own.exists())

    def test_vitaforges_messages_go_to_the_drafts_own_log(self):
        self.run_game("log")
        self.assertEqual((self.own / "vitaforge-log.txt").read_text(), "hello 5\nagain\n")
        self.run_game("log")
        self.assertEqual((self.own / "vitaforge-log.txt").read_text(), "hello 5\nagain\n")

    def test_vitaforges_messages_also_reach_the_emulators_log_at_once(self):
        ran = subprocess.run([str(self.harness), "log-then-stop"], cwd=self.package, capture_output=True, text=True)
        self.assertEqual(ran.stderr, "shown\n")


@unittest.skipUnless(GCC, "needs gcc on Linux")
class StoppedGameTests(unittest.TestCase):
    """A game stopped part-way, or a call that fails, with a rename that behaves as VitaSDK's does."""

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.root = Path(temporary.name).resolve()
        cls.package, cls.own = cls.root / "package", cls.root / "data" / "own"
        cls.harness = cls.root / "harness"
        redirect = cls.root / "vitaforge_files.o"
        paths = [f'-DVFD_PACKAGE_ROOT="{cls.package}"', f'-DVFD_OWN_ROOT="{cls.own}"']
        common = [GCC, "-std=gnu11", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-Werror", f"-I{port_draft.RUNTIME}", *paths]
        for command in (
                [*common, *[f"-D__real_{call}=stand_in_{call}"
                            for call in ("fopen", "freopen", "open", "rename", "unlink")], "-c",
                 str(port_draft.RUNTIME / "vitaforge_files.c"), "-o", str(redirect)],
                [*common, "-DVFD_STAND_IN", "-pthread", str(STAND_INS / "files_harness.c"),
                 str(STAND_INS / "vita_stand_ins.c"), str(redirect), *port_draft.wrap_options(False),
                 "-o", str(cls.harness)]):
            built = subprocess.run(command, capture_output=True, text=True)
            if built.returncode:
                raise AssertionError(built.stderr)

    def setUp(self):
        self.reset()

    def reset(self):
        for folder in (self.package, self.own.parent):
            shutil.rmtree(folder, ignore_errors=True)
        make(self.package, PACKAGED)
        self.own.parent.mkdir()

    def start(self, *scenario, stop=None, fail=None):
        env = {name: value for name, value in os.environ.items() if name not in ("VFD_STOP_AT", "VFD_FAIL")}
        if stop:
            env["VFD_STOP_AT"] = str(stop)
        if fail:
            env["VFD_FAIL"] = fail
        return subprocess.run([str(self.harness), *scenario], cwd=self.package, env=env, capture_output=True,
                              text=True, timeout=30)

    def run_game(self, *scenario, fail=None):
        ran = self.start(*scenario, fail=fail)
        self.assertEqual(ran.returncode, 0, f"{scenario}: {ran.stdout}{ran.stderr}")

    def stops(self, before, during):
        """Runs `during` once for each step it can be stopped before, yielding with the state it left."""
        for stop in range(1, 40):
            self.reset()
            self.run_game(*before)
            ran = self.start(*during, stop=stop)
            if not ran.returncode:
                self.assertGreater(stop, 3, "the rename was never stopped part-way")
                return
            self.assertEqual(ran.returncode, 9, f"{during}: {ran.stdout}{ran.stderr}")
            yield stop
        self.fail("the rename never finished")

    def after_each_stop(self, before, during, firsts, check):
        """For every step `during` can be stopped at, runs check(first) from the state that stop left."""
        kept = self.root / "stopped"
        for stop in self.stops(before, during):
            shutil.rmtree(kept, ignore_errors=True)
            shutil.copytree(self.own, kept)
            for first in firsts:
                with self.subTest(stopped_at_step=stop, first_call=first):
                    shutil.rmtree(self.own)
                    shutil.copytree(kept, self.own)
                    check(first)

    def check_replacement(self, source, newer):
        def check(first):
            self.run_game("survived", first, newer)
            if first == "delete":
                self.run_game("stays-deleted")

        calls = ("read", "list", "stat", "access", "open", "move", "delete")
        self.after_each_stop(["save-old"], ["replace", source], calls, check)

    def check_not_back(self, during, moved):
        self.after_each_stop(["save-old"], [during], ("read", "list", "stat"),
                             lambda first: self.run_game("not-back", first, moved))

    def test_a_stop_while_replacing_a_save_leaves_the_old_or_the_new_one(self):
        self.check_replacement("settings.tmp", "new\n")

    def test_a_stop_while_moving_a_packaged_file_over_a_save(self):
        self.check_replacement("data/level.txt", "level\n")

    def test_changing_only_the_case_of_a_name_keeps_the_file(self):
        self.run_game("recase")

    def test_a_stop_while_changing_the_case_of_a_name_keeps_the_file(self):
        for stop in self.stops(["recase-one"], ["recase-now"]):
            with self.subTest(stopped_before_step=stop):
                self.run_game("recase-survived")

    def test_a_stop_while_deleting_a_save_never_brings_the_packaged_file_back(self):
        self.check_not_back("delete-save", "deleted")

    def test_a_stop_while_renaming_a_save_never_brings_the_packaged_file_back(self):
        self.check_not_back("move-save", "moved")

    def test_a_deleted_file_stays_deleted_when_making_it_again_fails(self):
        self.run_game("remake-fails", fail="/saved/")
        self.run_game("still-gone")

    def test_delete_and_rename_fail_when_the_note_cannot_be_written(self):
        self.run_game("save-old")
        self.run_game("no-notes", fail="/removed/")

    def test_a_delete_or_rename_that_fails_leaves_no_note(self):
        for scenario, failing in (("delete-fails", "/saved/settings.cfg"), ("move-fails", "/saved/kept.cfg")):
            with self.subTest(scenario):
                self.reset()
                self.run_game("save-old")
                self.run_game(scenario, fail=failing)
                self.assertEqual([p for p in (self.own / "removed").rglob("*") if p.is_file()], [])

    def test_reading_during_a_replacement_does_not_undo_it(self):
        self.run_game("save-old")
        self.run_game("replace-while-reading")
        self.run_game("survived", "read", "new\n")


@unittest.skipUnless(GCC, "needs gcc on Linux")
class MemoryDefaultTests(unittest.TestCase):
    def heap_mb(self, *extra, flags=()):
        with tempfile.TemporaryDirectory() as temporary:
            root = make(Path(temporary), {"main.c": (
                "#include <stdio.h>\nextern unsigned int _newlib_heap_size_user;\n"
                'int main(void) { printf("%u", _newlib_heap_size_user / 1048576); return 0; }\n'), **dict(extra)})
            built = subprocess.run(
                [GCC, "-std=gnu11", *flags, str(port_draft.RUNTIME / "vitaforge_heap.c"),
                 *[str(root / name) for name in ("main.c", *dict(extra))], "-o", str(root / "heap")],
                capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            return int(subprocess.run([str(root / "heap")], capture_output=True, text=True).stdout)

    def test_the_default_the_setting_and_a_games_own_value(self):
        self.assertEqual(self.heap_mb(), 192)
        self.assertEqual(self.heap_mb(flags=("-DVFD_HEAP_MB=64",)), 64)
        own = ("own.c", "unsigned int _newlib_heap_size_user = 100 * 1024 * 1024;\n")
        self.assertEqual(self.heap_mb(own), 100)


class DraftContentsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def draft(self, files, name="game"):
        return port_draft.draft(make(self.root / name, files), folder="vita-port/game-1", identity="ab" * 32)

    def test_every_draft_gets_saves_and_memory(self):
        draft = self.draft(PLAIN_GAME)
        self.assertEqual(sorted(draft["files"]), [f"{ADDED}/settings.txt", f"{ADDED}/vitaforge_args.c",
                                                  f"{ADDED}/vitaforge_files.c",
                                                  f"{ADDED}/vitaforge_files.h", f"{ADDED}/vitaforge_heap.c",
                                                  f"{ADDED}/vitaforge_unix.c"])
        cmake, settings = draft["cmake"], draft["files"][f"{ADDED}/settings.txt"]
        _, folder = port_draft.draft_ids("game", "ab" * 32)
        self.assertIn(f'VFD_OWN_ROOT=\\"ux0:data/{folder}\\"', cmake)
        for call in ("fopen", "freopen", "open", "mkdir", "remove", "unlink", "rename", "opendir", "stat"):
            self.assertIn(f'--wrap={call}"', cmake)
        self.assertNotIn("SDL_GetPrefPath", cmake)
        self.assertIn("\nmemory = 192\n", settings)
        self.assertNotIn("screen =", settings)
        notes = draft["notes"][:8]  # the report shows only the first few
        saves = " ".join(note for note in notes if note.startswith("Saves and settings:"))
        memory = next(note for note in notes if note.startswith("Memory:"))
        self.assertIn(f"ux0:data/{folder}/saved", saves)
        self.assertIn(f"ux0:data/{folder}/vitaforge-log.txt", saves)
        self.assertIn(f"vita-port/game-1/{ADDED}/settings.txt", memory)
        self.assertIn("192 MB", memory)

    def test_an_sdl_games_preference_folder_is_the_drafts_own(self):
        draft = self.draft(SDL_GAME)
        self.assertIn("--wrap=SDL_GetPrefPath", draft["cmake"])
        self.assertIn("VFD_SDL", draft["cmake"])

    def test_a_game_that_sets_its_own_memory_is_told_apart(self):
        draft = self.draft(dict(PLAIN_GAME, **{"heap.c": "unsigned int _newlib_heap_size_user = 1 << 26;\n"}))
        memory = next(note for note in draft["notes"] if note.startswith("Memory:"))
        self.assertIn("sets its own", memory)

    def test_no_added_code_writes_to_the_shared_sdl_log(self):
        for name in ("vitaforge_draft.c", "vitaforge_files.c", "vitaforge_heap.c"):
            code = (port_draft.RUNTIME / name).read_text(encoding="utf-8")
            self.assertNotRegex(code, r"\bSDL_Log\w*\s*\(", name)


@unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
class VitaBuildTests(unittest.TestCase):
    """A real VitaSDK build: the game's, SDL's and the C++ library's file calls all reach the redirect."""

    GAME = {
        "main.cpp": (
            "#include <SDL.h>\n#include <cstdio>\n#include <fstream>\n#include <sys/stat.h>\n"
            "extern \"C\" void in_c(void);\n"
            "int main(int argc, char **argv) {\n"
            "    std::ofstream(\"a.txt\") << argc;\n"
            "    SDL_RWops *f = SDL_RWFromFile(argv[0], \"wb\"); if (f) SDL_RWclose(f);\n"
            "    SDL_free(SDL_GetPrefPath(\"org\", \"app\")); mkdir(\"d\", 0777); in_c(); return 0;\n}\n"),
        "calls.c": (
            "#include <dirent.h>\n#include <stdio.h>\n#include <unistd.h>\n"
            "void in_c(void) { char b[64]; DIR *d = opendir(\".\"); if (d) { readdir(d); closedir(d); }\n"
            "    rename(\"a\", \"b\"); remove(\"b\"); unlink(\"c\"); chdir(\"d\"); getcwd(b, 64); truncate(\"a\", 0); }\n"),
    }

    def build(self, files, settings=None):
        sdk = linux_build.find_sdk()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        source = make(Path(temporary.name) / "game", files)
        draft = port_draft.draft(source)
        make(source, {"CMakeLists.txt": draft["cmake"], **draft["files"]})
        if settings is not None:
            make(source, {f"{ADDED}/settings.txt": settings})
        env = dict(os.environ, VITASDK=str(sdk), PATH=f"{sdk / 'bin'}{os.pathsep}{os.environ['PATH']}")
        build = source / "build"
        configured = subprocess.run(["cmake", "-S", str(source), "-B", str(build),
                                     f"-DCMAKE_TOOLCHAIN_FILE={sdk / 'share' / 'vita.toolchain.cmake'}"],
                                    env=env, capture_output=True, text=True, timeout=300)
        if configured.returncode:
            return None, configured.stderr
        built = subprocess.run(["cmake", "--build", str(build)], env=env,
                               capture_output=True, text=True, timeout=600)
        self.assertEqual(built.returncode, 0, built.stdout[-3000:] + built.stderr[-3000:])
        return build / "game", None

    def tool(self, name, *args):
        sdk = linux_build.find_sdk()
        return subprocess.run([str(sdk / "bin" / f"arm-vita-eabi-{name}"), *args], capture_output=True, text=True,
                              check=True).stdout

    def heap_mb(self, elf):
        address = next(int(line.split()[0], 16) for line in self.tool("nm", str(elf)).splitlines()
                       if line.endswith(" _newlib_heap_size_user"))
        dump = self.tool("objdump", "-s", f"--start-address={address:#x}", f"--stop-address={address + 4:#x}",
                         str(elf))
        word = next(line.split()[1] for line in dump.splitlines() if line.startswith(" "))
        return int.from_bytes(bytes.fromhex(word), "little") // 1048576

    def test_the_games_sdls_and_the_cpp_librarys_calls_are_redirected(self):
        elf, error = self.build(self.GAME)
        self.assertIsNone(error)
        calls = {}
        function = None
        for line in self.tool("objdump", "-d", "--no-show-raw-insn", "-C", str(elf)).splitlines():
            if line.endswith(">:"):
                function = line.split(" <", 1)[1][:-2]
            elif "<__wrap_" in line:
                calls.setdefault(function, set()).add(line.split("<__wrap_", 1)[1].split(">")[0].split("+")[0])
        everything = set().union(*calls.values())
        self.assertLessEqual({"fopen", "opendir", "readdir", "closedir", "rename", "remove", "unlink", "chdir",
                              "getcwd", "truncate", "mkdir", "SDL_GetPrefPath"}, everything)
        self.assertIn("fopen", calls.get("SDL_RWFromFile", set()))
        self.assertTrue(any("basic_file" in name and "fopen" in called for name, called in calls.items()), calls.keys())
        self.assertEqual(self.heap_mb(elf), 192)

    def test_the_memory_setting_and_a_games_own_value(self):
        elf, error = self.build(PLAIN_GAME, "memory = 128 # smaller\n")
        self.assertIsNone(error)
        self.assertEqual(self.heap_mb(elf), 128)
        own = dict(PLAIN_GAME, **{"heap.c": "unsigned int _newlib_heap_size_user = 96 * 1024 * 1024;\n"})
        elf, error = self.build(own)
        self.assertIsNone(error)
        self.assertEqual(self.heap_mb(elf), 96)
        for wrong in ("lots", "4000", "8", ""):
            elf, error = self.build(PLAIN_GAME, f"memory = {wrong}\n")
            self.assertIsNone(elf)
            self.assertIn("memory in vitaforge-draft/settings.txt", error)


if __name__ == "__main__":
    unittest.main()
