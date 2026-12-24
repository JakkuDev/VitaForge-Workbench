import json
import tempfile
import unittest
from pathlib import Path

from vitaforge.core.projects import (
    ProjectError,
    ProjectStore,
    Workspace,
    suggest_folder_name,
    validate_project_name,
)


class ProjectStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = ProjectStore()

    def test_create_attach_reopen_and_history(self):
        project = self.store.create(self.root / "My Port", "My Port")
        self.assertTrue((project.root / ".vitaforge" / "project.json").is_file())
        source = self.root / "source"
        source.mkdir()
        exe = self.root / "game.exe"
        exe.write_bytes(b"MZ")
        vpk_file = self.root / "game.vpk"
        vpk_file.write_bytes(b"not a zip")

        self.store.attach(project, "source", source)
        self.store.attach(project, "executable", exe)
        self.store.attach(project, "vpk", vpk_file)
        self.store.add_report(project, {
            "id": "20260101T000000Z-vpk-0123abcd",
            "kind": "vpk",
            "result_json": "reports/20260101T000000Z-vpk-0123abcd/result.json",
            "report_markdown": "reports/20260101T000000Z-vpk-0123abcd/report.md",
            "report_text": "reports/20260101T000000Z-vpk-0123abcd/report.txt",
        })

        reopened = self.store.open(project.root)
        self.assertEqual(reopened.name, "My Port")
        self.assertEqual(Path(reopened.artifacts["source"]["path"]), source.resolve())
        self.assertEqual(Path(reopened.artifacts["executable"]["path"]), exe.resolve())
        self.assertEqual(Path(reopened.artifacts["vpk"]["path"]), vpk_file.resolve())
        self.assertEqual(len(reopened.reports), 1)

    def test_create_rejects_nonempty_folder_and_bad_names(self):
        folder = self.root / "occupied"
        folder.mkdir()
        (folder / "keep.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(ProjectError):
            self.store.create(folder, "Occupied")
        with self.assertRaises(ProjectError):
            validate_project_name("   ")
        with self.assertRaises(ProjectError):
            validate_project_name("bad\nname")
        self.assertEqual(suggest_folder_name('A/B: "test"'), "A-B- -test-")
        self.assertEqual(suggest_folder_name("CON"), "CON-project")

    def test_attach_checks_kind_and_type(self):
        project = self.store.create(self.root / "proj", "proj")
        file_path = self.root / "file.exe"
        file_path.write_bytes(b"MZ")
        with self.assertRaises(ProjectError):
            self.store.attach(project, "source", file_path)
        with self.assertRaises(ProjectError):
            self.store.attach(project, "executable", self.root)
        with self.assertRaises(ProjectError):
            self.store.attach(project, "not-a-kind", file_path)

    def test_open_rejects_plain_folder_and_bad_manifest(self):
        plain = self.root / "plain"
        plain.mkdir()
        with self.assertRaises(ProjectError):
            self.store.open(plain)
        project = self.store.create(self.root / "proj", "proj")
        project.manifest_path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(ProjectError):
            self.store.open(project.root)
        project.manifest_path.write_text(json.dumps({"schema": 99}), encoding="utf-8")
        with self.assertRaises(ProjectError):
            self.store.open(project.root)

    def test_report_id_rejects_traversal(self):
        project = self.store.create(self.root / "proj", "proj")
        for bad in ("../outside", "20260101T000000Z-vpk-0123abcd/../../x", ""):
            with self.assertRaises(ProjectError):
                self.store.report_paths(project, bad)

    def test_workspace_remembers_dedupes_and_persists(self):
        config = self.root / "config"
        workspace = Workspace(config)
        first = self.store.create(self.root / "first", "First")
        second = self.store.create(self.root / "second", "Second")
        workspace.remember(first)
        workspace.remember(second)
        workspace.remember(first)
        entries = workspace.entries()
        # Opening one again does not move it: the newest addition stays on top.
        self.assertEqual([item["name"] for item in entries], ["Second", "First"])
        self.assertEqual(max(entries, key=lambda item: item["opened_at"])["name"], "First")
        self.assertTrue(all(item["exists"] for item in entries))
        # New Workspace instance reads the persisted list.
        self.assertEqual([item["name"] for item in Workspace(config).entries()], ["Second", "First"])
        # Missing projects remain visible but marked unavailable.
        first.manifest_path.unlink()
        entries = Workspace(config).entries()
        self.assertFalse(entries[1]["exists"])

    def test_a_full_list_drops_the_project_opened_longest_ago(self):
        workspace = Workspace(self.root / "config")
        projects = [self.store.create(self.root / f"p{number}", f"P{number}") for number in range(9)]
        for project in projects[:8]:
            workspace.remember(project)
        workspace.remember(projects[0])
        workspace.remember(projects[8])
        self.assertEqual([item["name"] for item in workspace.entries()],
                         ["P8", "P7", "P6", "P5", "P4", "P3", "P2", "P0"])


if __name__ == "__main__":
    unittest.main()
