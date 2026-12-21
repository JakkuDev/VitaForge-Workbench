import json
import tempfile
import unittest
from pathlib import Path

from vitaforge.core.projects import ProjectStore
from vitaforge.core.reports import render_markdown, render_text
from vitaforge.core.service import InspectionService
from vitaforge.tests.helpers import make_pe, make_source, make_vpk


class InspectionServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = ProjectStore()
        self.project = self.store.create(self.root / "port", "Fixture Port")
        self.service = InspectionService(self.store)

    def test_snapshots_json_markdown_text_and_history(self):
        source = make_source(self.root / "src")
        exe = make_pe(self.root / "fixture.exe")
        package = make_vpk(self.root / "fixture.vpk")
        self.store.attach(self.project, "source", source)
        self.store.attach(self.project, "executable", exe)
        self.store.attach(self.project, "vpk", package)

        first = self.service.run(self.project, "executable")
        second = self.service.run(self.project, "executable")
        third = self.service.run(self.project, "vpk")
        fourth = self.service.run(self.project, "source")

        self.assertEqual(len({first["id"], second["id"], third["id"], fourth["id"]}), 4)
        reopened = self.store.open(self.project.root)
        self.assertEqual(len(reopened.reports), 4)
        self.assertEqual([entry["kind"] for entry in reopened.reports], ["executable", "executable", "vpk", "source"])

        for result in (first, second, third, fourth):
            paths = self.store.report_paths(self.project, result["id"])
            self.assertTrue(all(path.is_file() for path in paths.values()))
            saved = json.loads(paths["result_json"].read_text(encoding="utf-8"))
            self.assertEqual(saved["id"], result["id"])
            self.assertEqual(saved["status"], "complete")
            markdown = paths["report_markdown"].read_text(encoding="utf-8")
            text = paths["report_text"].read_text(encoding="utf-8")
            self.assertIn("# VitaForge inspection:", markdown)
            self.assertIn("## Capability status", markdown)
            self.assertIn("## Blockers", markdown)
            self.assertIn("CAPABILITY STATUS", text)
            self.assertIn("LIMITATIONS", text)
            self.assertEqual(self.store.load_result(self.project, result["id"])["id"], result["id"])

    def test_failed_inspection_is_also_retained(self):
        bad = self.root / "broken.exe"
        bad.write_bytes(b"not a PE")
        self.store.attach(self.project, "executable", bad)
        result = self.service.run(self.project, "executable")
        self.assertEqual(result["status"], "error")
        self.assertTrue(result["blockers"])
        reopened = self.store.open(self.project.root)
        self.assertEqual(reopened.reports[0]["status"], "error")
        self.assertEqual(reopened.reports[0]["blocker_count"], 1)
        saved = self.store.load_result(reopened, result["id"])
        markdown = render_markdown(saved)
        self.assertIn("BLOCKER", markdown)
        self.assertIn("UNKNOWN", render_text(saved))

    def test_missing_attachment_is_a_project_error(self):
        with self.assertRaises(Exception) as context:
            self.service.run(self.project, "vpk")
        self.assertIn("No vpk package", str(context.exception))

    def test_existing_project_data_survives_attach_change(self):
        first = self.root / "first.exe"
        second = self.root / "second.exe"
        make_pe(first)
        make_pe(second, managed=True)
        self.store.attach(self.project, "executable", first)
        self.service.run(self.project, "executable")
        self.store.attach(self.project, "executable", second)
        reopened = self.store.open(self.project.root)
        self.assertEqual(Path(reopened.artifacts["executable"]["path"]).name, "second.exe")
        self.assertEqual(len(reopened.reports), 1)
        self.assertEqual(reopened.reports[0]["artifact_name"], "first.exe")


if __name__ == "__main__":
    unittest.main()
