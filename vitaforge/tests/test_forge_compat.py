import tempfile
import unittest
from pathlib import Path

from vitaforge import forge
from vitaforge.tests.helpers import make_pe, make_source, make_vpk


class LegacyWrapperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_source_wrapper_keeps_text_output(self):
        report = forge.source(make_source(self.root / "src"))
        self.assertIn("CMake", report)
        self.assertIn("dependencies:", report)

    def test_pe_wrapper_keeps_legacy_text_markers(self):
        report = forge.inspect_pe(make_pe(self.root / "fixture.exe"))
        self.assertIn("32-bit x86 candidate", report)
        self.assertIn("IMPORT INVENTORY", report)
        self.assertIn("CreateFileA", report)

    def test_vpk_wrapper_keeps_legacy_text_markers(self):
        report = forge.package(make_vpk(self.root / "fixture.vpk"))
        self.assertIn("Archive CRC passed", report)
        self.assertIn("Title ID  VFTE00001", report)
        self.assertIn("Physical hardware remains unverified", report)

    def test_package_wrapper_still_raises_on_unsafe_archive(self):
        path = self.root / "unsafe.vpk"
        import zipfile
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("sce_sys/../invalid", b"")
        with self.assertRaises(ValueError) as context:
            forge.package(path)
        self.assertIn("Unsafe", str(context.exception))

    def test_build_action_is_disabled_and_does_not_use_another_worktree(self):
        with self.assertRaises(RuntimeError) as context:
            forge.build()
        self.assertIn("disabled", str(context.exception))
        self.assertEqual(forge.main(["build"]), 2)

    def test_python_sources_do_not_reference_the_old_build_worktree(self):
        app_root = Path(__file__).resolve().parent.parent
        for path in app_root.rglob("*.py"):
            if "vendor" in path.parts or "tests" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("recomp-test", text, path)
            if path != app_root / "builder" / "command.py":  # the one place allowed to reach WSL
                self.assertNotIn("wsl.exe", text, path)

    def test_backend_has_no_tkinter_or_process_execution(self):
        core = Path(__file__).resolve().parent.parent / "core"
        for path in core.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("tkinter", text, path)
            self.assertNotIn("subprocess", text, path)
            self.assertNotIn("os.system", text, path)

    def test_ui_modules_compile_without_a_display(self):
        ui = Path(__file__).resolve().parent.parent / "ui"
        for path in ui.glob("*.py"):
            compile(path.read_text(encoding="utf-8"), str(path), "exec")


if __name__ == "__main__":
    unittest.main()
