"""Package builds. The last group runs real VitaSDK builds and is skipped where there is none."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path, PurePosixPath
from time import monotonic, sleep

from vitaforge.builder import linux_build
from vitaforge.builder.command import build_command, linux_path
from vitaforge.core import packaging
from vitaforge.core.projects import ProjectError, ProjectStore
from vitaforge.core.service import InspectionService, artifact_metadata
from vitaforge.ui.inspection_job import BuildJob

CMAKE = """cmake_minimum_required(VERSION 3.16)
project(fixture C)
include("$ENV{VITASDK}/share/vita.cmake" REQUIRED)
add_executable(fixture main.c)
vita_create_self(fixture.self fixture)
vita_create_vpk(fixture.vpk VFTE00903 fixture.self)
"""
# Puts its own source path in the program, as assert() does.
GOOD = "const char *volatile where; int main(void) { where = __FILE__; return 0; }\n"


class CommandTests(unittest.TestCase):
    def test_windows_paths_become_wsl_paths(self):
        self.assertEqual(linux_path(r"C:\Users\A B\game"), "/mnt/c/Users/A B/game")
        self.assertEqual(linux_path("D:\\"), "/mnt/d/")
        self.assertEqual(linux_path(r"\\wsl.localhost\Ubuntu\home\a\game"), "/home/a/game")
        self.assertEqual(linux_path(r"\\wsl$\Ubuntu"), "/")
        with self.assertRaisesRegex(ValueError, "network share"):
            linux_path(r"\\server\share\game")

    def test_windows_goes_through_wsl_without_a_shell(self):
        command = build_command(Path("request.json"), windows=True)
        self.assertEqual(command[:4], ["wsl.exe", "-e", "python3", "-B"])
        self.assertNotIn("wsl.exe", build_command(Path("request.json"), windows=False))


class DistributionTests(unittest.TestCase):
    def command(self, *paths):
        return build_command(PurePosixPath("C:/t/request.json"), windows=True, paths=paths)

    def test_the_distribution_holding_the_source_runs_the_build(self):
        for share in (r"\\wsl.localhost\Debian\home\a\game", r"\\wsl$\Debian\home\a\game",
                      "//wsl.localhost/Debian/home/a/game"):
            with self.subTest(share):
                command = self.command(share, "C:/projects/p")
                self.assertEqual(command[:4], ["wsl.exe", "-d", "Debian", "-e"])
        self.assertEqual(self.command("C:/games/x")[:2], ["wsl.exe", "-e"])  # the default one

    def test_folders_in_two_distributions_are_refused_clearly(self):
        with self.assertRaisesRegex(ValueError, "different WSL distributions \\(Debian and Ubuntu\\)"):
            self.command("//wsl.localhost/Debian/home/a/game", "//wsl$/Ubuntu/home/a/project")


class CopyTests(unittest.TestCase):
    def test_copy_skips_history_outputs_and_links(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            for name in ("main.c", ".git/config", "build-vita/old.o", "sub/a.c"):
                (source / name).parent.mkdir(parents=True, exist_ok=True)
                (source / name).write_text(name, encoding="utf-8")
            (root / "secret").write_text("outside", encoding="utf-8")
            try:
                (source / "link").symlink_to(root / "secret")
                links = 1
            except OSError:
                links = 0
            first = linux_build.copy_source(source, root / "one")
            copied = sorted(p.relative_to(root / "one").as_posix() for p in (root / "one").rglob("*") if p.is_file())
            self.assertEqual(copied, ["main.c", "sub/a.c"])
            self.assertEqual(first["skipped_links"], links)
            self.assertEqual(linux_build.copy_source(source, root / "two")["sha256"], first["sha256"])


class CancelCopyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_copying_stops_when_asked(self):
        source = self.root / "source"
        source.mkdir()
        (source / "a.c").write_text("x", encoding="utf-8")
        asked = threading.Event()
        asked.set()
        with self.assertRaises(linux_build.Canceled):
            linux_build.copy_source(source, self.root / "copy", asked)
        self.assertFalse((self.root / "copy" / "a.c").exists())

    @unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
    def test_cancel_during_the_copy_deletes_only_after_it_stops(self):
        source = self.root / "source"
        source.mkdir()
        for number in range(2000):
            (source / f"f{number:04d}.c").write_text("x", encoding="utf-8")
        (self.root / "out").mkdir()
        request = self.root / "request.json"
        request.write_text(json.dumps({"source": str(source), "out": str(self.root / "out")}), encoding="utf-8")
        seen = self.root / "removed"
        # Runs the real builder, with each copied file slowed so that the cancel lands mid-copy.
        wrapper = """import os, shutil, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from vitaforge.builder import linux_build
copying, copy, rmtree, chmod = [], linux_build.copy_source, shutil.rmtree, os.chmod
def counted(*args):
    copying.append(1)
    try:
        return copy(*args)
    finally:
        copying.pop()
def noted(path, *args, **kwargs):
    if Path(path).name.startswith("job-"):
        Path(sys.argv[3]).write_text("during the copy" if copying else "after the copy")
    return rmtree(path, *args, **kwargs)
def slow(*args):
    time.sleep(0.01)
    chmod(*args)
linux_build.copy_source, shutil.rmtree, os.chmod = counted, noted, slow
linux_build.main([sys.argv[2]])
"""
        environment = {**os.environ, "HOME": str(self.root / "home"), "VITASDK": str(linux_build.find_sdk())}
        process = subprocess.Popen(
            [sys.executable, "-B", "-c", wrapper, str(Path(__file__).resolve().parents[2]), str(request), str(seen)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=environment)
        self.addCleanup(process.kill)
        builds = self.root / "home" / ".cache" / "vitaforge" / "build"
        until = monotonic() + 30
        while len(list(builds.glob("job-*/source/*.c"))) < 30:
            self.assertLess(monotonic(), until, "the copy did not start")
            sleep(0.02)
        process.stdin.close()
        process.wait(10)  # far less than the 20 seconds the whole copy takes
        self.assertEqual(seen.read_text(encoding="utf-8"), "after the copy")
        self.assertEqual(list(builds.glob("job-*")), [])


class FlagTests(unittest.TestCase):
    def test_project_compiler_flags_are_kept(self):
        config = {"build": {"options": ["-DCMAKE_C_FLAGS=-DGAME=1", "CMAKE_CXX_FLAGS:STRING=-fno-rtti", "-DOTHER=2"]}}
        c, cxx = linux_build.prefix_map_options(config, PurePosixPath("/x/source"))  # it only runs on Linux
        self.assertEqual(c, 'CMAKE_C_FLAGS=-DGAME=1 -ffile-prefix-map="/x/source"=.')
        self.assertEqual(cxx, 'CMAKE_CXX_FLAGS=-fno-rtti -ffile-prefix-map="/x/source"=.')


class ResultTests(unittest.TestCase):
    ARTIFACT = {"name": "game", "path": "game"}

    def test_missing_header_is_explained(self):
        outcome = {"ok": False, "stage": "build", "errors": [
            {"file": "src/gl.h", "line": 4, "message": "vitaGL.h: No such file or directory"}]}
        result = packaging.build_result(self.ARTIFACT, outcome, None)
        self.assertEqual(result["data"]["verdict"], "failed")
        self.assertIn("src/gl.h:4", result["blockers"][0])
        self.assertIn("vitaGL.h", [f["message"] for f in result["findings"] if f["category"] == "Likely cause"][0])

    def test_success_needs_a_saved_package(self):
        outcome = {"ok": True, "stage": "build", "errors": []}
        self.assertEqual(packaging.build_result(self.ARTIFACT, outcome, None)["data"]["verdict"], "failed")
        built = packaging.build_result(self.ARTIFACT, outcome, "packages/game.vpk")
        self.assertEqual((built["data"]["verdict"], built["blockers"]), ("built", []))


@unittest.skipUnless(os.name != "nt" and linux_build.find_sdk(), "needs VitaSDK on Linux")
class RealBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "my game"
        self.source.mkdir()
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "project", "Build")
        self.store.attach(self.project, "source", self.source)

    def write(self, main=GOOD, cmake=CMAKE):
        (self.source / "main.c").write_text(main, encoding="utf-8")
        (self.source / "CMakeLists.txt").write_text(cmake, encoding="utf-8")

    def build(self, seen=None):
        job = BuildJob(self.project.root, self.source)
        until = monotonic() + 300
        while monotonic() < until:
            if seen is not None:
                seen.add(job.progress())
            outcome = job.poll()
            if outcome is not None:
                return job, outcome
            sleep(0.1)
        job.cancel()
        self.fail("build did not finish")

    def test_build_produces_a_package_and_leaves_the_source_alone(self):
        self.write()
        seen = set()
        job, outcome = self.build(seen)
        self.assertTrue(outcome["ok"], outcome["errors"])
        self.assertTrue(any(text.startswith("Building…") for text in seen), seen)
        self.assertEqual(sorted(p.name for p in self.source.iterdir()), ["CMakeLists.txt", "main.c"])
        package = Path(job.package_path)
        self.assertEqual(package.parent, self.project.root / "packages")
        self.assertIn("eboot.bin", zipfile.ZipFile(package).namelist())
        self.assertIn("vita-build.log", job.files)
        result = packaging.build_result(artifact_metadata("source", self.source), outcome, job.package_path)
        InspectionService(self.store).save_snapshot(self.project, result, job.files)
        self.assertEqual(self.project.reports[-1]["run_outcome"], "Built")

        again, second = self.build()
        def members(path):
            with zipfile.ZipFile(path) as archive:
                return {name: archive.read(name) for name in archive.namelist()}
        self.assertEqual(members(again.package_path), members(job.package_path))
        self.assertFalse(any("temporary build folder" in note for note in outcome["notes"]), outcome["notes"])

    def test_compile_error_names_the_file_in_the_source(self):
        self.write(main="int main(void) { return missing; }\n")
        job, outcome = self.build()
        self.assertFalse(outcome["ok"])
        self.assertEqual(outcome["errors"][0]["file"], "main.c")
        self.assertIsNone(job.package_path)

    def test_folder_without_any_source_is_explained(self):
        job, outcome = self.build()
        self.assertIn("No C or C++ source files", outcome["errors"][0]["message"])

    def test_cancel_stops_the_build_and_its_processes(self):
        marker = self.root / "started"
        self.write(cmake=CMAKE + f'add_custom_target(slow ALL COMMAND touch "{marker}" COMMAND sleep 97)\n')
        job = BuildJob(self.project.root, self.source)
        until = monotonic() + 120
        while not marker.exists() and monotonic() < until:
            self.assertIsNone(job.poll())
            sleep(0.1)
        self.assertTrue(marker.exists())
        job.cancel()
        with self.assertRaisesRegex(ProjectError, "canceled"):
            while monotonic() < until and job.poll() is None:
                sleep(0.1)
        self.assertEqual(job.process.returncode, 3, "the builder should stop itself, not be killed")
        running = []
        for entry in Path("/proc").iterdir():
            try:
                if (entry / "cmdline").read_bytes() == b"sleep\x0097\x00":
                    running.append(entry.name)
            except OSError:
                pass
        self.assertEqual(running, [])


if __name__ == "__main__":
    unittest.main()
