from copy import deepcopy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vitaforge.core.inspections import run_inspection
from vitaforge.core.limits import Limits
from vitaforge.core.projects import ProjectError, ProjectStore, atomic_write_text
from vitaforge.core.service import InspectionService
from vitaforge.tests.helpers import make_pe, make_source


class SnapshotIntegrityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "project", "Fixture")
        self.source = make_source(self.root / "source")
        self.store.attach(self.project, "source", self.source)
        self.service = InspectionService(self.store)

    def assert_no_snapshots(self):
        self.assertEqual(list(self.project.reports_dir.iterdir()), [])
        self.assertEqual(self.project.reports, [])
        self.assertEqual(self.store.open(self.project.root).reports, [])

    def test_manifest_limit_keeps_project_reopenable(self):
        original = self.project.manifest_path.read_bytes()
        self.store.limits = Limits(max_manifest_bytes=len(original) + 10)
        with self.assertRaisesRegex(ProjectError, "manifest limit"):
            self.service.run(self.project, "source")
        self.assertEqual(self.project.manifest_path.read_bytes(), original)
        self.assert_no_snapshots()

    def test_snapshot_write_failure_rolls_back(self):
        def fail_second(path, text):
            if path.name == "report.md":
                raise RuntimeError("synthetic renderer/write failure")
            atomic_write_text(path, text)
        with patch("vitaforge.core.service.atomic_write_text", side_effect=fail_second):
            with self.assertRaises(RuntimeError):
                self.service.run(self.project, "source")
        self.assert_no_snapshots()

    def test_report_limit_rejects_before_snapshot_write(self):
        with self.assertRaisesRegex(ProjectError, "report size limit"):
            InspectionService(self.store, Limits(max_report_bytes=32)).run(self.project, "source")
        self.assert_no_snapshots()

    def test_metadata_saved_before_and_after_inspection(self):
        exe = make_pe(self.root / "fixture.exe")
        self.store.attach(self.project, "executable", exe)
        size_before = exe.stat().st_size
        def inspect_then_modify(*args, **kwargs):
            result = run_inspection(*args, **kwargs)
            with exe.open("ab") as handle:
                handle.write(b"changed")
            return result
        with patch("vitaforge.core.service.run_inspection", side_effect=inspect_then_modify):
            result = self.service.run(self.project, "executable")
        self.assertEqual(result["artifact"]["size"], size_before)
        self.assertEqual(result["artifact_after"]["size"], size_before + 7)
        self.assertTrue(any("changed during inspection" in item for item in result["limitations"]))

    def test_recover_complete_snapshot_after_manifest_commit_was_interrupted(self):
        manifest = self.project.manifest_path.read_text(encoding="utf-8")
        completed = self.service.run(self.project, "source")
        atomic_write_text(self.project.manifest_path, manifest)
        project = self.store.open(self.project.root)
        folder = project.reports_dir / completed["id"]
        self.assertEqual(project.reports, [])
        recovered = self.service.recover_snapshot(project, folder)
        self.assertEqual(recovered["id"], completed["id"])
        self.assertEqual(self.store.load_result(project, recovered["id"]), recovered)
        with self.assertRaisesRegex(ProjectError, "already in project history"):
            self.service.recover_snapshot(project, folder)
        self.assertEqual(len(self.store.open(project.root).reports), 1)

    def test_recovery_preserves_incomplete_snapshot_without_registering_it(self):
        folder = self.project.reports_dir / "20260101T000000Z-source-12345678"
        folder.mkdir()
        (folder / "result.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ProjectError, "incomplete"):
            self.service.recover_snapshot(self.project, folder)
        self.assertTrue(folder.exists())
        self.assertEqual(self.store.open(self.project.root).reports, [])

    def test_result_for_replaced_attachment_cannot_be_committed(self):
        result = self.service.inspect(self.project, "source")
        replacement = make_source(self.root / "new-source")
        self.store.attach(self.store.open(self.project.root), "source", replacement)
        with self.assertRaisesRegex(ProjectError, "attachment .* was changed"):
            self.service.save_snapshot(self.project, result)
        self.assert_no_snapshots()

    def test_corrupt_snapshot_cannot_be_opened_or_recovered(self):
        manifest = self.project.manifest_path.read_text(encoding="utf-8")
        result = self.service.run(self.project, "source")
        folder = self.project.reports_dir / result["id"]
        cases = [
            ("artifact", "a path instead of an object"),
            ("findings", ["a string instead of a finding"]),
            ("capabilities", [{"level": []}]),
            ("details_text", float("inf")),
        ]
        for field, invalid in cases:
            with self.subTest(field=field):
                corrupted = deepcopy(result)
                corrupted[field] = invalid
                (folder / "result.json").write_text(json.dumps(corrupted), encoding="utf-8")
                with self.assertRaises(ProjectError):
                    self.store.load_result(self.project, result["id"])
        atomic_write_text(self.project.manifest_path, manifest)
        reopened = self.store.open(self.project.root)
        result["artifact"]["name"] = []
        (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
        with self.assertRaises(ProjectError):
            self.service.recover_snapshot(reopened, folder)
        self.assertEqual(reopened.reports, [])
        self.assertTrue(folder.exists())
