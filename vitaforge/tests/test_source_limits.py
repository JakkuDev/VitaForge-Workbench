import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vitaforge.core.inspections import run_inspection
from vitaforge.core.limits import Limits
from vitaforge.tests.helpers import make_source


class SourceLimitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = make_source(Path(tmp.name) / "source")

    def assert_limit(self, **bounds):
        result = run_inspection("source", self.source, Limits(**bounds))
        self.assertEqual(result["status"], "error", result)
        self.assertIn("limit", result["details_text"].lower())

    def test_malformed_toml(self):
        (self.source / "vita.toml").write_text("[app\n", encoding="utf-8")
        result = run_inspection("source", self.source)
        self.assertEqual(result["status"], "error")
        self.assertIn("TOML", result["details_text"])

    def test_system_exit_converted(self):
        with patch("vitaforge.core.inspections.scan.scan", side_effect=SystemExit(1)):
            result = run_inspection("source", self.source)
        self.assertEqual(result["status"], "error")
        self.assertIn("SystemExit", result["details_text"])

    def test_oversized_config(self):
        (self.source / "vita.toml").write_text("#" * 64, encoding="utf-8")
        self.assert_limit(max_config_bytes=32)

    def test_oversized_ud_config(self):
        (self.source / "ud.toml").write_text("#" * 64, encoding="utf-8")
        self.assert_limit(max_config_bytes=32)

    def test_decompiler_config_and_plan_contents_are_not_exported(self):
        (self.source / "ud.toml").write_text('note = "private-config-fixture"\n', encoding="utf-8")
        (self.source / "DECOMP_PLAN.md").write_text("- [x] private-plan-fixture\n", encoding="utf-8")
        result = run_inspection("source", self.source)
        self.assertEqual(result["status"], "complete", result)
        inventory = result["data"]["project"]["ud"]
        self.assertTrue(inventory["config_present"])
        self.assertEqual(inventory["done_criterion"], {"total": 1, "done": 1})
        serialized = json.dumps(result)
        self.assertNotIn("private-config-fixture", serialized)
        self.assertNotIn("private-plan-fixture", serialized)

    def test_oversized_progress(self):
        (self.source / "ud.toml").write_text("", encoding="utf-8")
        decomp = self.source / "decomp"
        decomp.mkdir()
        (decomp / "progress.json").write_text(" " * 64, encoding="utf-8")
        self.assert_limit(max_workspace_bytes=32)

    def test_oversized_plan(self):
        (self.source / "ud.toml").write_text("", encoding="utf-8")
        (self.source / "DECOMP_PLAN.md").write_text("#" * 64, encoding="utf-8")
        self.assert_limit(max_workspace_bytes=32)

    def test_oversized_image(self):
        assets = self.source / "assets"
        assets.mkdir()
        (assets / "large.jpg").write_bytes(b"\xff\xd8" + b"\0" * 64)
        self.assert_limit(max_source_image_bytes=32)

    def test_source_file_limit(self):
        # A file over the limit for one file is passed over and listed; it no longer stops the check.
        result = run_inspection("source", self.source, Limits(max_source_file_bytes=10))
        self.assertEqual(result["status"], "complete", result)
        self.assertGreater(result["data"]["not_read"]["files_total"], 0)

    def test_source_entry_limit(self):
        self.assert_limit(max_source_entries=1)

    def test_asset_entry_limit(self):
        assets = self.source / "assets"
        assets.mkdir()
        (assets / "one.txt").write_text("one")
        (assets / "two.txt").write_text("two")
        self.assert_limit(max_source_asset_entries=1)

    def test_total_read_limit(self):
        self.assert_limit(max_source_read_bytes=32)
