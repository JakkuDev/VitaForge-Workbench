import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vitaforge.core.inspections import run_inspection
from vitaforge.core.projects import ProjectStore
from vitaforge.core.service import InspectionService
from vitaforge.tests.helpers import make_pe, make_source
from vita_porter import sfo


class UntrustedInputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_param_sfo_entries_sharing_one_value_are_refused(self):
        count, size = 300, 100_000
        keys = b"".join(b"%05x\0" % i for i in range(count))
        start = 20 + 16 * count
        index = b"".join(struct.pack("<HHIII", i * 6, 0x204, size, size, 0) for i in range(count))
        data = b"\0PSF" + struct.pack("<IIII", 0x101, start, start + len(keys), count) + index + keys + b"A" * size
        with self.assertRaises(ValueError):
            sfo.parse(data)
        with self.assertRaises(ValueError):
            sfo.parse(sfo.build({"TITLE_ID": "A" * 5000}))
        self.assertEqual(sfo.parse(sfo.build({"TITLE_ID": "ABCD00001"}))["TITLE_ID"], "ABCD00001")

    def test_history_entry_keeps_a_short_summary(self):
        store = ProjectStore()
        service = InspectionService(store)
        project = store.create(self.tmp / "p", "p")
        store.attach(project, "source", make_source(self.tmp / "s"))
        result = service.inspect(project, "source")
        result["summary"] = "x" * 900_000
        service.save_snapshot(project, result)
        self.assertLessEqual(len(project.reports[0]["summary"]), 500)
        self.assertEqual(len(store.load_result(project, result["id"])["summary"]), 900_000)

    def inspect_with_assets(self, outside, marker):
        """Inspect a source whose vita.toml names an outside folder; return the error and any look at that folder."""
        source = self.tmp / "s"
        if not source.exists():
            make_source(source)
        (source / "vita.toml").write_text(f"[assets]\nsource = '{outside}'\n", encoding="utf-8")
        looked, real = [], Path.is_dir

        def spy(path, *args, **kwargs):
            if marker in str(path):
                looked.append(str(path))
                return False  # never pass it on: on Windows that could contact another computer
            return real(path, *args, **kwargs)

        with patch.object(Path, "is_dir", spy):
            result = run_inspection("source", source)
        return result.get("error") or "", looked

    def test_configured_asset_folder_outside_the_source_is_not_looked_at(self):
        for outside in (r"\\elsewhere\share", "//elsewhere/share", "/elsewhere", r"C:\elsewhere", "C:elsewhere",
                        r"\elsewhere", "../elsewhere", r"..\elsewhere", "data/../../elsewhere"):
            with self.subTest(outside):
                error, looked = self.inspect_with_assets(outside, "elsewhere")
                self.assertEqual(looked, [])
                self.assertIn("inside the attached source folder", error)

    def test_configured_asset_folder_inside_the_source_still_works(self):
        source = make_source(self.tmp / "s")
        (source / "game files" / "art").mkdir(parents=True)
        (source / "vita.toml").write_text('[assets]\nsource = "game files/art"\n', encoding="utf-8")
        result = run_inspection("source", source)
        self.assertEqual(result["status"], "complete", result.get("error"))
        self.assertEqual(Path(result["data"]["assets"]["dir"]), (source / "game files" / "art").resolve())

    @unittest.skipUnless(os.name == "nt", "Windows network paths")
    def test_windows_network_path_is_real_but_not_looked_at(self):
        # \\localhost is this computer, so nothing else is contacted.
        outside = (self.tmp / "elsewhere").resolve()
        outside.mkdir()
        share = rf"\\localhost\{outside.drive[0]}$" + str(outside)[2:]
        if not Path(share).is_dir():
            self.skipTest("this account cannot open its own drive as a network share")
        error, looked = self.inspect_with_assets(share, "elsewhere")
        self.assertEqual(looked, [])
        self.assertIn("inside the attached source folder", error)

    def test_attaching_keeps_history_added_by_another_window(self):
        store = ProjectStore()
        project = store.create(self.tmp / "p", "p")
        store.attach(project, "source", make_source(self.tmp / "s"))
        other = store.open(project.root)
        InspectionService(store).run(project, "source")
        store.attach(other, "executable", make_pe(self.tmp / "g.exe"))
        saved = store.open(project.root)
        self.assertEqual((len(saved.reports), set(saved.artifacts)), (1, {"source", "executable"}))
        self.assertEqual(len(other.reports), 1)


if __name__ == "__main__":
    unittest.main()
