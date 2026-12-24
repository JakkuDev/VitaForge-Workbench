"""Two windows on one project, damaged packages, and an app that is closed by force during a job."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from vitaforge.builder import linux_build
from vitaforge.core import emulator, job_folder, worker
from vitaforge.core.job_folder import LOCK_NAME, PREFIX, UNLOCKED_SECONDS, JobFolder, remove_abandoned
from vitaforge.core.locks import FileLock, saving
from vitaforge.core.projects import ProjectChanged, ProjectError, ProjectStore, describe_error
from vitaforge.core.service import InspectionService
from vitaforge.emu import worker as emulator_worker
from vitaforge.tests.helpers import make_source, make_vpk, sfo
from vitaforge.ui.inspection_job import EmulatorJob, InspectionJob

ROOT = Path(__file__).resolve().parents[2]
SAVE_MANY = """
import sys
from vitaforge.core.projects import ProjectStore
from vitaforge.core.service import InspectionService
store = ProjectStore()
project = store.open(sys.argv[1])
service = InspectionService(store)
print("ready", flush=True)
sys.stdin.readline()
for _ in range(15):
    service.run(project, "source")
"""


def wait_for(condition, seconds=20):
    until = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > until:
            return False
        time.sleep(0.02)
    return True


class ProjectCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "project", "Fixture")
        self.store.attach(self.project, "source", make_source(self.root / "source"))
        self.service = InspectionService(self.store)


class TwoWindowTests(ProjectCase):
    def test_a_save_that_lands_inside_another_is_kept(self):
        other = self.store.open(self.project.root)
        first, second = (self.service.inspect(self.project, "source") for _ in range(2))
        original, threads = self.store.add_report, []

        def add_while_another_saves(project, entry):
            if not threads:
                threads.append(threading.Thread(target=InspectionService(ProjectStore()).save_snapshot,
                                                args=(other, second)))
                threads[0].start()
                time.sleep(0.3)  # long enough for it to finish, if nothing holds it back
            original(project, entry)

        with mock.patch.object(self.store, "add_report", side_effect=add_while_another_saves):
            self.service.save_snapshot(self.project, first)
        threads[0].join(20)
        saved = {entry["id"] for entry in self.store.open(self.project.root).reports}
        self.assertEqual(saved, {first["id"], second["id"]})

    def test_separate_processes_saving_at_once_lose_nothing(self):
        windows = [subprocess.Popen([sys.executable, "-c", SAVE_MANY, str(self.project.root)], cwd=ROOT, text=True,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                   for _ in range(3)]
        for window in windows:
            self.assertEqual(window.stdout.readline().strip(), "ready")
        for window in windows:
            window.stdin.write("go\n")
            window.stdin.flush()
        for window in windows:
            _, errors = window.communicate(timeout=60)
            self.assertEqual(window.returncode, 0, errors)
        self.assertEqual(len(self.store.open(self.project.root).reports), 45)

    def test_a_project_file_another_program_is_reading_is_waited_for(self):
        """Windows refuses to replace a file that is open elsewhere, such as in another window or a virus scanner."""
        result = self.service.inspect(self.project, "source")
        reader = self.project.manifest_path.open("rb")
        timer = threading.Timer(0.5, reader.close)
        timer.start()
        self.addCleanup(timer.join)
        self.service.save_snapshot(self.project, result)
        self.assertEqual([entry["id"] for entry in self.store.open(self.project.root).reports], [result["id"]])

    def test_saving_works_while_the_project_file_is_read_all_the_time(self):
        stop = threading.Event()
        problems = []

        def read():
            while not stop.is_set():
                try:
                    ProjectStore().open(self.project.root)
                except ProjectError as exc:
                    problems.append(str(exc))

        readers = [threading.Thread(target=read) for _ in range(2)]
        for reader in readers:
            reader.start()
        try:
            for _ in range(15):
                self.service.run(self.project, "source")
        finally:
            stop.set()
            for reader in readers:
                reader.join()
        self.assertEqual(problems, [])
        self.assertEqual(len(self.store.open(self.project.root).reports), 15)

    def test_a_stuck_window_is_named_instead_of_waited_for_without_end(self):
        result = self.service.inspect(self.project, "source")
        with saving(), mock.patch("vitaforge.core.locks.SAVE_WAIT_SECONDS", 0.05):
            with self.assertRaisesRegex(ProjectError, "Another VitaForge window"):
                self.service.save_snapshot(self.project, result)
        self.assertEqual(list(self.project.reports_dir.iterdir()), [])
        self.service.save_snapshot(self.project, result)

    def test_a_changed_attachment_is_told_apart_and_explained(self):
        result = self.service.inspect(self.project, "source")
        self.store.attach(self.store.open(self.project.root), "source", make_source(self.root / "other"))
        with self.assertRaisesRegex(ProjectChanged, 'attachment "Source folder" was changed.*another VitaForge window'):
            self.service.save_snapshot(self.project, result)
        self.assertEqual(list(self.project.reports_dir.iterdir()), [])


class DamagedPackageTests(unittest.TestCase):
    def package(self, param: bytes) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "damaged.vpk"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("eboot.bin", b"x")
            archive.writestr("sce_sys/param.sfo", param)
        return path

    def test_every_cut_short_param_sfo_is_an_explained_error(self):
        whole = sfo.build({"TITLE_ID": "VFTE00001", "TITLE": "Fixture", "ATTRIBUTE2": 0})
        explained = 0
        for length in range(len(whole)):
            path = self.package(whole[:length])
            try:
                emulator.package_identity(path)  # only the padding was lost
            except ProjectError as exc:
                self.assertNotIn("unpack", str(exc))
                explained += "damaged" in str(exc)
        self.assertGreater(explained, 20)

    def test_damaged_compressed_data_is_an_explained_error(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = make_vpk(Path(temporary.name) / "game.vpk")
        with zipfile.ZipFile(path) as archive:
            entry = archive.getinfo("sce_sys/param.sfo")
        data = bytearray(path.read_bytes())
        start = entry.header_offset + 30 + len(entry.filename)
        data[start:start + entry.compress_size] = b"\xff" * entry.compress_size
        path.write_bytes(data)
        with self.assertRaisesRegex(ProjectError, "Could not read the VPK"):
            emulator.package_identity(path)


class PlainErrorTests(ProjectCase):
    def test_expected_errors_have_no_code_name(self):
        self.assertEqual(describe_error(ProjectError("Vita3K is already running.")), "Vita3K is already running.")
        self.assertEqual(describe_error(FileNotFoundError(2, "Not found", "a.txt")), "Not found: a.txt")
        self.assertEqual(describe_error(SystemExit("Bad vita.toml.")), "Bad vita.toml.")
        self.assertIn("KeyError", describe_error(KeyError("x")))  # a fault in VitaForge itself

    def test_workers_pass_on_plain_errors(self):
        out = self.root / "outcome.json"
        for main, second in ((worker.main, "vpk"), (emulator_worker.main, str(self.root / "steps.txt"))):
            (self.root / "steps.txt").write_text("shot", encoding="utf-8")
            with self.subTest(main.__module__), \
                    mock.patch(f"{main.__module__}.watch_app"):
                main([str(self.project.root), second, str(out)])
                error = json.loads(out.read_text(encoding="utf-8"))["error"]
                self.assertRegex(error, "vpk|VPK")
                self.assertNotIn("Error", error)
        self.assertIs(linux_build.describe_error.__name__, describe_error.__name__)


# Stands in for the app: it starts a real job, says where, and waits to be killed.
APP = """
import sys, time
from vitaforge.ui.inspection_job import EmulatorJob, InspectionJob
class Emulator(EmulatorJob):
    def command(self, project_root, kind):
        command = super().command(project_root, kind)
        return [sys.executable, "-c", sys.argv[3], *command[3:]]
class Inspection(InspectionJob):
    def command(self, project_root, kind):
        return [sys.executable, "-c", sys.argv[3], *super().command(project_root, kind)[3:]]
job = (Emulator(sys.argv[2], "wait 100", 100) if sys.argv[1] == "emulator" else Inspection(sys.argv[2], "source"))
print(job.output.parent, flush=True)
time.sleep(60)
"""
SLOW_INSPECTION = """
import sys, time
from vitaforge.core import worker
from vitaforge.core.service import InspectionService
InspectionService.inspect = lambda *a: time.sleep(60)
worker.main(sys.argv[1:])
"""
# An emulator that installs for a second after the app has gone, then would play for 100 seconds.
FAKE_EMULATOR = """
import sys, time
from pathlib import Path
from vitaforge.emu import worker
folder = Path(sys.argv[1])
class Session:
    def __init__(self, *a):
        self.finish = None
        (folder / "started").touch()
    def running(self): return True
    def install_finished(self): return self.finish is not None and time.monotonic() > self.finish
    def game_ready(self):
        if self.finish is None and self.stopping(): self.finish = time.monotonic() + 1
        return self.install_finished()
    def install_activity(self): return time.monotonic()
    def install_progress(self): return time.monotonic()
    def install_failure(self): return None
    def close_prompts(self): pass
    def hung(self): return False
    def log_text(self): return ""
    def close(self): (folder / ("closed" if self.install_finished() else "closed too soon")).touch()
worker.find_vita3k = lambda *a: Path(sys.executable)
real = worker.run
worker.run = lambda *a, **k: real(*a, session_type=Session, **k)
raise SystemExit(worker.main(sys.argv[1:]))
"""


class ClosedByForceTests(ProjectCase):
    def start_app(self, kind, code):
        app = subprocess.Popen([sys.executable, "-c", APP, kind, str(self.project.root), code], cwd=ROOT, text=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(app.stdout.close)
        self.addCleanup(app.wait, 10)
        self.addCleanup(app.kill)
        return app, Path(app.stdout.readline().strip())

    def test_an_inspection_ends_and_leaves_no_folder(self):
        app, folder = self.start_app("inspection", SLOW_INSPECTION)
        self.assertTrue(folder.is_dir())
        time.sleep(1)
        self.assertTrue(folder.is_dir(), "the worker stopped while the app was open")
        app.kill()
        self.assertTrue(wait_for(lambda: not folder.exists()))

    def test_an_emulator_test_finishes_its_install_then_closes_vita3k(self):
        self.store.attach(self.project, "vpk", make_vpk(self.root / "game.vpk"))
        app, folder = self.start_app("emulator", FAKE_EMULATOR)
        marks = self.project.root
        self.assertTrue(wait_for((marks / "started").exists))
        app.kill()
        self.assertTrue(wait_for(lambda: not folder.exists()), "the worker or its folder is still there")
        self.assertTrue((marks / "closed").exists())
        self.assertFalse((marks / "closed too soon").exists())

    def test_leftover_folders_are_removed_and_those_in_use_are_kept(self):
        def folder(name, age, locked):
            path = self.root / f"{PREFIX}{name}"
            path.mkdir()
            (path / "file.txt").write_text("x", encoding="utf-8")
            if locked:
                (path / LOCK_NAME).touch()
            os.utime(path, (time.time() - age,) * 2)
            return path

        left = folder("killed", 60, True)
        new = folder("new", 0, True)
        old_version = folder("old", UNLOCKED_SECONDS + 60, False)
        may_be_running = folder("recent", 3600, False)
        in_use = folder("busy", UNLOCKED_SECONDS + 60, True)
        lock = FileLock(in_use / LOCK_NAME)
        self.addCleanup(lock.close)
        self.assertTrue(lock.acquire())
        other = self.root / "someone-elses"
        other.mkdir()
        self.assertEqual(remove_abandoned(self.root), 2)
        self.assertEqual([p.exists() for p in (left, new, old_version, may_be_running, in_use, other)],
                         [False, True, False, True, True, True])

    def test_an_open_apps_folder_is_locked_and_goes_with_its_job(self):
        kept = JobFolder()
        self.addCleanup(kept.cleanup)
        with mock.patch.object(job_folder, "NEW_SECONDS", -1):
            remove_abandoned(Path(kept.name).parent)
        self.assertTrue(Path(kept.name).is_dir())
        kept.cleanup()
        self.assertFalse(Path(kept.name).exists())

    def test_a_job_that_ends_normally_is_unaffected(self):
        job = InspectionJob(self.project.root, "source")
        result = None

        def done():
            nonlocal result
            result = job.poll()
            return result is not None

        self.assertTrue(wait_for(done))
        self.assertEqual(result["status"], "complete")
        self.assertFalse(job.output.parent.exists())
        self.assertTrue(job.process.stdin.closed)
        self.assertTrue(issubclass(EmulatorJob, InspectionJob))


if __name__ == "__main__":
    unittest.main()
