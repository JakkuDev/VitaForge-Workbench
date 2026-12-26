"""Taking a project off the list, and what may go to the Recycle Bin with it."""
import gc
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from vitaforge.core import removal
from vitaforge.core.projects import ProjectChanged, ProjectError, ProjectStore, Workspace
from vitaforge.tests.helpers import make_source

try:
    import tkinter as tk
    from vitaforge.ui import app as app_module
except ImportError:
    tk = None


def setUpModule():
    """See test_own_ai: Python must not clear away an earlier test's window on the thread that moves files."""
    gc.collect()
    gc.disable()
    unittest.addModuleCleanup(gc.enable)
    unittest.addModuleCleanup(gc.collect)


class Fixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        changed = mock.patch.dict(os.environ, {"VITAFORGE_CONFIG_DIR": str(self.root / "config")})
        changed.start()
        self.addCleanup(changed.stop)
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "project", "Fixture")
        self.source = make_source(self.root / "game")
        self.store.attach(self.project, "source", self.source)
        for name in ("packages", "vita-port", "ai-fixes"):
            (self.project.root / name).mkdir()
            (self.project.root / name / "file.txt").write_text("made", encoding="utf-8")


class RemovalTests(Fixture):
    def test_forgetting_leaves_the_files_and_the_other_projects(self):
        other = self.store.create(self.root / "other", "Other")
        for project in (self.project, other):
            Workspace().remember(project)
        Workspace().forget(self.project.root)
        self.assertEqual([item["name"] for item in Workspace().entries()], ["Other"])
        self.store.open(self.project.root)
        shutil.rmtree(other.root)
        Workspace().forget(other.root)
        self.assertEqual(Workspace().entries(), [])

    def test_a_folder_with_nothing_else_in_it_goes_whole(self):
        going = removal.plan(self.project)
        self.assertTrue(going.whole_folder)
        self.assertEqual(going.paths, [self.project.root])
        self.assertEqual(going.going[-1], ".vitaforge")

    def test_what_vitaforge_did_not_make_stays(self):
        (self.project.root / "my notes.txt").write_text("mine", encoding="utf-8")
        going = removal.plan(self.project)
        self.assertEqual(going.staying, ("my notes.txt",))
        self.assertEqual(going.paths, [self.project.root / name for name in removal.MADE])

    def test_a_game_inside_the_project_stays(self):
        self.store.attach(self.project, "source", make_source(self.project.root / "packages" / "game"))
        going = removal.plan(self.project)
        self.assertEqual(going.staying, ("packages",))
        self.assertNotIn(self.project.root, going.paths)

    def test_a_link_is_not_followed(self):
        shutil.rmtree(self.project.root / "packages")
        try:
            (self.project.root / "packages").symlink_to(self.source, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"no links here: {exc}")
        self.assertEqual(removal.plan(self.project).staying, ("packages",))

    def test_nothing_goes_if_the_folder_changed_after_the_user_agreed(self):
        agreed = removal.plan(self.project)
        (self.project.root / "new.txt").write_text("mine", encoding="utf-8")
        with mock.patch.object(removal, "recycle") as recycle:
            with self.assertRaises(ProjectChanged):
                removal.remove_files(self.store, agreed)
            recycle.assert_not_called()
            (self.project.root / "new.txt").unlink()
            removal.remove_files(self.store, agreed)
            recycle.assert_called_once_with([self.project.root], 0)

    def test_without_a_recycle_bin_nothing_is_deleted(self):
        with mock.patch.object(removal, "has_recycle_bin", return_value=False), self.assertRaises(ProjectError):
            removal.recycle([self.project.root])
        self.assertTrue(self.project.root.is_dir())

    @unittest.skipUnless(os.name == "nt", "the Recycle Bin is Windows'")
    def test_files_really_go_to_the_recycle_bin(self):
        self.assertFalse(removal.has_recycle_bin(Path(r"\\wsl.localhost\Ubuntu\home")))
        kept = self.project.root / "my notes – ü.txt"
        kept.write_text("mine", encoding="utf-8")
        removal.remove_files(self.store, removal.plan(self.project))
        self.assertEqual([path.name for path in self.project.root.iterdir()], [kept.name])
        whole = self.store.create(self.root / "whole – ü", "Whole")
        removal.remove_files(self.store, removal.plan(whole))
        self.assertFalse(whole.root.exists())
        self.assertTrue((self.source / "main.c").is_file())
        records = b"".join(path.read_bytes() for path in Path(whole.root.anchor, "$Recycle.Bin").glob("*/$I*"))
        for path in (whole.root, self.project.root / "packages", self.project.root / ".vitaforge"):
            self.assertIn(str(path).encode("utf-16-le"), records)


@unittest.skipIf(tk is None, "Tk is not installed")
class RemoveWindowTests(Fixture):
    def open_window(self):
        Workspace().remember(self.project)
        try:
            window = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no window can be opened: {exc}")
        self.addCleanup(window.destroy)
        app = app_module.VitaForgeApp(window)
        window.geometry("1040x700")
        window.update()
        return app

    def ask(self, app, target="remove", bin=True):
        with mock.patch.object(removal, "has_recycle_bin", return_value=bin):
            app.scene.targets[target].invoke()
        app.root.update()
        return app._remove_dialog

    @staticmethod
    def words(widget):
        own = [str(widget.cget("text"))] if widget.winfo_class() in ("Label", "TButton", "Checkbutton") else []
        return "\n".join(own + [RemoveWindowTests.words(child) for child in widget.winfo_children()])

    def finish(self, app, dialog):
        until = time.monotonic() + 10
        while dialog.moving and time.monotonic() < until:
            app.root.update()
            time.sleep(.01)
        self.assertFalse(dialog.moving)

    def test_cancel_changes_nothing(self):
        app = self.open_window()
        dialog = self.ask(app)
        self.assertEqual(dialog.window.focus_get(), dialog.cancel)
        dialog.cancel.invoke()
        self.assertEqual(app.project.root, self.project.root)
        self.assertEqual(len(app._recent), 1)

    def test_files_are_kept_unless_the_box_is_ticked(self):
        other = self.store.create(self.root / "other", "Other")
        Workspace().remember(other)
        app = self.open_window()
        dialog = self.ask(app)
        self.assertFalse(dialog.with_files.get())
        with mock.patch.object(removal, "recycle") as recycle:
            dialog.confirm.invoke()
            recycle.assert_not_called()
        self.assertEqual(app.project.root, other.root)
        self.assertEqual([item["name"] for item in app._recent], ["Other"])
        self.assertTrue(self.project.manifest_path.is_file())

    def test_the_last_project_goes_with_its_files(self):
        app = self.open_window()
        dialog = self.ask(app)
        self.assertIn(str(self.source), self.words(dialog.window))
        dialog.box.invoke()
        self.assertEqual(dialog.confirm.cget("text"), "Remove and delete files")
        with mock.patch.object(removal, "recycle", side_effect=lambda paths, window: [shutil.rmtree(p) for p in paths]):
            dialog.confirm.invoke()
            dialog.close()  # not while files are moving
            self.finish(app, dialog)
        self.assertFalse(self.project.root.exists())
        self.assertTrue(self.source.is_dir())
        self.assertIsNone(app.project)
        self.assertIn("start-new", app.scene.targets)
        self.assertNotIn("remove", app.scene.targets)

    def test_a_problem_keeps_the_project_in_the_list(self):
        app = self.open_window()
        dialog = self.ask(app)
        dialog.box.invoke()
        with mock.patch.object(removal, "recycle", side_effect=ProjectError("One is in use.")):
            dialog.confirm.invoke()
            self.finish(app, dialog)
        self.assertIn("One is in use.", self.words(dialog.window))
        self.assertEqual(len(Workspace().entries()), 1)
        dialog.cancel.invoke()

    def test_a_missing_project_can_be_removed_by_clicking_it(self):
        gone = self.store.create(self.root / "gone", "test")
        Workspace().remember(gone)
        shutil.rmtree(gone.root)
        app = self.open_window()
        dialog = self.ask(app, f"project:{gone.root}")
        self.assertIsNone(dialog.box)
        self.assertIn("can't be found", self.words(dialog.window))
        dialog.confirm.invoke()
        self.assertEqual([item["name"] for item in app._recent], ["Fixture"])
        self.assertEqual(app.project.root, self.project.root)

    def test_files_of_a_project_that_cannot_be_read_or_recycled_are_left(self):
        app = self.open_window()
        dialog = self.ask(app, bin=False)
        self.assertIsNone(dialog.box)
        self.assertIn("Recycle Bin", self.words(dialog.window))
        dialog.close()
        self.project.manifest_path.write_text("{", encoding="utf-8")
        for target in ("remove", f"project:{self.project.root}"):
            dialog = self.ask(app, target)
            self.assertIsNone(dialog.box)
            self.assertIn("can't be opened", self.words(dialog.window))
            dialog.close()

    def test_not_during_a_run(self):
        app = self.open_window()
        app._set_busy(True, "Checking…")
        self.assertFalse(app.scene.targets["remove"].enabled)


if __name__ == "__main__":
    unittest.main()
