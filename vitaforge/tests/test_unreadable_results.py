"""A saved result the system won't let this user read: VitaForge must open anyway, and must not make such results."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from vitaforge.core.projects import ProjectError, ProjectStore, Workspace
from vitaforge.core.service import InspectionService
from vitaforge.tests.helpers import icacls, make_source, permissions
from vitaforge.tests.test_ask_ai import build, error

try:
    import tkinter as tk
    from vitaforge.ui import app as app_module
except ImportError:
    tk = None


class UnreadableResultTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        changed = mock.patch.dict(os.environ, {"VITAFORGE_CONFIG_DIR": str(self.root / "config")})
        changed.start()
        self.addCleanup(changed.stop)
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "project", "Fixture")
        self.store.attach(self.project, "source", make_source(self.root / "source"))

    def save_failed_build(self):
        source = self.project.artifacts["source"]["path"]
        result = build([error("GL/glew.h: No such file or directory")], {"name": "source", "path": source})
        InspectionService(self.store).save_snapshot(self.project, result)
        return self.project.reports_dir / result["id"]

    def refuse(self, folder):
        """Have every look inside the folder answered with "Access is denied"."""
        real = os.stat

        def stat(path, *arguments, **options):
            if isinstance(path, (str, os.PathLike)) and folder in Path(path).parents:
                raise PermissionError(13, "Access is denied", str(path))
            return real(path, *arguments, **options)
        refused = mock.patch("os.stat", stat)
        refused.start()
        self.addCleanup(refused.stop)

    def lock(self, folder):
        """The real thing, on Windows: nobody may read what is in the folder."""
        # Not everything on the folder itself, or icacls could not undo it.
        self.addCleanup(icacls, folder, "/remove:d", "*S-1-1-0")
        icacls(folder, "/deny", "*S-1-1-0:(OI)(IO)RX")
        icacls(folder, "/deny", "*S-1-1-0:(RD)")
        with self.assertRaises(PermissionError):
            (folder / "result.json").is_file()

    def check_window(self):
        if tk is None:
            self.skipTest("Tk is not installed")
        Workspace().remember(self.project)
        try:
            window = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no window can be opened: {exc}")
        self.addCleanup(window.destroy)
        app = app_module.VitaForgeApp(window)
        window.update()
        self.assertEqual(app.project.root, self.project.root)
        app._switch_tab("inspections")
        self.assertIn("not allowed to open this saved result", app._report_text.get("1.0", "end"))
        app._select_report(self.project.reports[0]["id"])
        self.assertIn("Summary", app._report_text.get("1.0", "end"))

    def test_the_window_opens_and_the_other_results_still_show(self):
        self.save_failed_build()
        self.refuse(self.save_failed_build())
        self.check_window()

    def test_a_refused_result_is_explained(self):
        folder = self.save_failed_build()
        self.refuse(folder)
        with self.assertRaisesRegex(ProjectError, "not allowed to open this saved result"):
            self.store.load_result(self.project, folder.name)

    def test_a_refused_project_folder_is_explained(self):
        self.refuse(self.root)
        with self.assertRaises(ProjectError):
            self.store.open(self.project.root)

    @unittest.skipUnless(os.name == "nt", "Windows permissions")
    def test_the_window_opens_when_windows_refuses_a_result(self):
        self.save_failed_build()
        self.lock(self.save_failed_build())
        self.check_window()

    @unittest.skipUnless(os.name == "nt", "Windows permissions")
    def test_a_saved_result_has_the_permissions_of_its_project(self):
        icacls(self.project.root, "/grant", "*S-1-1-0:(OI)(CI)R")  # one that only comes from the project
        folder = self.save_failed_build()
        plain = self.project.reports_dir / "plain"
        plain.mkdir()
        (plain / "file").write_text("x")
        self.assertEqual(permissions(folder), permissions(plain))
        self.assertEqual(permissions(folder / "result.json"), permissions(plain / "file"))
        # How results used to be made, to show that this test can tell.
        with tempfile.TemporaryDirectory(dir=self.project.reports_dir) as private:
            (Path(private) / "staged").mkdir()
            moved = (Path(private) / "staged").rename(self.project.reports_dir / "moved")
        self.assertNotEqual(permissions(moved), permissions(plain))


if __name__ == "__main__":
    unittest.main()
