import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from vitaforge.core import inspections
from vitaforge.core.inspections import CAPABILITY_LEVELS, run_inspection
from vitaforge.core.limits import Limits
from vitaforge.core.projects import ProjectStore
from vitaforge.tests.helpers import make_pe, make_source, make_unsafe_vpk, make_vpk


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def assert_result_shape(self, result, _kind):
        self.assertIn(result["status"], ("complete", "error"))
        for key in ("summary", "findings", "blockers", "capabilities", "details_text", "data", "limitations"):
            self.assertIn(key, result)
        for finding in result["findings"]:
            self.assertIn(finding["severity"], ("blocker", "warning", "info", "pass"))
        for capability in result["capabilities"]:
            self.assertIn(capability["level"], CAPABILITY_LEVELS)
        json.dumps(result, allow_nan=False)

    def test_source_inspection_is_structured(self):
        source = make_source(self.root / "src")
        result = run_inspection("source", source)
        self.assert_result_shape(result, "source")
        self.assertEqual(result["status"], "complete")
        self.assertIn("CMake", result["summary"])
        self.assertTrue(any(cap["level"] == "unsupported" and "Automatic" in cap["name"] for cap in result["capabilities"]))
        self.assertIn("build:", result["details_text"])

    def test_source_inspection_reports_blockers(self):
        source = make_source(self.root / "blocked", include_vulkan=True)
        result = run_inspection("source", source)
        self.assertEqual(result["status"], "complete")
        self.assertTrue(result["blockers"])
        self.assertTrue(any("Vulkan" in item for item in result["blockers"]))

    def test_pe_inspection_reports_imports_and_safe_status(self):
        exe = make_pe(self.root / "sample.exe", imports={"KERNEL32.dll": ["CreateFileA"], "USER32.dll": ["MessageBoxA"]})
        result = run_inspection("executable", exe)
        self.assert_result_shape(result, "executable")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["data"]["cpu"], "x86")
        self.assertFalse(result["data"]["managed"])
        libraries = {item["name"]: item["functions"] for item in result["data"]["libraries"]}
        self.assertEqual(libraries["kernel32.dll"], ["CreateFileA"])
        self.assertEqual(libraries["user32.dll"], ["MessageBoxA"])
        self.assertIn("32-bit x86 candidate", result["details_text"])
        self.assertIn("No executable conversion", result["details_text"])
        levels = {item["level"] for item in result["capabilities"]}
        self.assertIn("experimental", levels)
        self.assertIn("unsupported", levels)
        self.assertIn("unknown", levels)
        self.assertFalse(result["blockers"])

    def test_pe_managed_and_64bit_are_outside_prototype(self):
        managed = make_pe(self.root / "managed.exe", managed=True)
        result = run_inspection("executable", managed)
        self.assertTrue(result["data"]["managed"])
        self.assertTrue(result["blockers"])
        self.assertTrue(any(cap["level"] == "unsupported" for cap in result["capabilities"]))

        x64 = make_pe(self.root / "x64.exe", machine=0x8664, imports={})
        result = run_inspection("executable", x64)
        self.assertEqual(result["data"]["cpu"], "x64")
        self.assertTrue(result["blockers"])

    def test_bad_pe_becomes_error_snapshot(self):
        bad = self.root / "bad.exe"
        bad.write_bytes(b"not a portable executable")
        result = run_inspection("executable", bad)
        self.assert_result_shape(result, "executable")
        self.assertEqual(result["status"], "error")
        self.assertTrue(result["blockers"])
        self.assertTrue(any("could not be read" in item for item in result["blockers"]))

    def test_pe_resource_limit_rejects_without_parsing(self):
        exe = make_pe(self.root / "sample.exe")
        result = run_inspection("executable", exe, limits=Limits(max_executable_bytes=16))
        self.assertEqual(result["status"], "error")
        self.assertIn("above the local inspection limit", result["blockers"][0])

    def test_vpk_valid_fixture(self):
        package = make_vpk(self.root / "sample.vpk")
        result = run_inspection("vpk", package)
        self.assert_result_shape(result, "vpk")
        self.assertEqual(result["status"], "complete")
        validation = result["data"]["validation"]
        self.assertTrue(validation["ok"], validation.get("fails"))
        self.assertEqual(result["data"]["archive"]["entries"], 7)
        self.assertIn("VFTE00001", result["details_text"])
        self.assertFalse(result["blockers"])
        cap_levels = {cap["level"] for cap in result["capabilities"]}
        self.assertIn("supported", cap_levels)
        self.assertIn("unknown", cap_levels)

    def test_vpk_checks_metadata_from_the_validated_archive(self):
        package = make_vpk(self.root / "same-archive.vpk")
        with (
            patch.object(inspections, "_validate_archive", wraps=inspections._validate_archive) as validate,
            patch.object(inspections.vpk, "check_archive", wraps=inspections.vpk.check_archive) as check,
        ):
            result = run_inspection("vpk", package)
        self.assertEqual(result["status"], "complete")
        validate.assert_called_once()
        check.assert_called_once()
        self.assertIs(validate.call_args.args[0], check.call_args.args[0])

    def test_a_vpk_without_home_screen_pictures_still_runs_so_that_is_one_warning(self):
        package = make_vpk(self.root / "incomplete.vpk", valid_livearea=False)
        result = run_inspection("vpk", package)
        self.assertEqual((result["status"], result["blockers"]), ("complete", []))
        about = [item for item in result["findings"] if item["category"] == "Home screen pictures"]
        self.assertEqual([item["severity"] for item in about], ["warning"])
        self.assertIn("does not stop the game", about[0]["message"])
        self.assertFalse([item for item in result["findings"] if "missing" in item["message"]])
        self.assertIn("0 failure(s)", result["summary"])

    def test_a_vpk_without_what_it_needs_to_start_is_blocked(self):
        whole = make_vpk(self.root / "whole.vpk")
        for number, gone in enumerate(("eboot.bin", "sce_sys/param.sfo")):
            package = self.root / f"without-{number}.vpk"
            with zipfile.ZipFile(whole) as old, zipfile.ZipFile(package, "w") as new:
                for name in old.namelist():
                    if name != gone:
                        new.writestr(name, old.read(name))
            blockers = run_inspection("vpk", package)["blockers"]
            self.assertTrue(any(f"{gone}: missing" in item for item in blockers), blockers)

    def test_vpk_progress_cross_check_uses_project_config(self):
        project_dir = self.root / "proj"
        project = ProjectStore().create(project_dir, "proj")
        package = make_vpk(project.root / "fixture.vpk", title_id="VFTE00001")
        (project.root / "vita.toml").write_text(
            '[app]\ntitle_id = "VFTE00002"\nassets = "embedded"\n', encoding="utf-8"
        )
        result = run_inspection("vpk", package, project=project)
        self.assertEqual(result["data"]["config_applied"], True)
        self.assertTrue(any("differs from" in item for item in result["blockers"]))

    def test_vpk_rejects_unsafe_paths(self):
        package = make_unsafe_vpk(self.root / "unsafe.vpk")
        result = run_inspection("vpk", package)
        self.assertEqual(result["status"], "error")
        self.assertIn("Unsafe archive path", result["blockers"][0])

    def test_vpk_resource_limit_can_be_tested_without_large_files(self):
        package = make_vpk(self.root / "sample.vpk")
        result = run_inspection("vpk", package, limits=Limits(max_archive_uncompressed_bytes=128))
        self.assertEqual(result["status"], "error")
        self.assertIn("exceeds local inspection limits", result["blockers"][0])


if __name__ == "__main__":
    unittest.main()
