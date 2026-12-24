"""What must survive when a file is briefly in use, a drive does not answer, or a saved result is damaged."""
import zipfile
from pathlib import Path
from unittest import mock

from vitaforge.core import emulator, projects
from vitaforge.core.projects import ProjectError, Workspace
from vitaforge.core.service import InspectionService
from vitaforge.tests.helpers import sfo
from vitaforge.tests.test_preview_faults import ProjectCase
from vitaforge.ui.inspection_job import InspectionJob

REFUSED = PermissionError(13, "Access is denied")


class KeptResultTests(ProjectCase):
    def test_a_project_list_that_cannot_be_read_is_not_emptied(self):
        workspace = Workspace(self.root / "config")
        workspace.remember(self.project)
        other = self.store.create(self.root / "other", "Other")
        with mock.patch.object(Path, "read_text", side_effect=REFUSED), self.assertRaises(OSError):
            workspace.remember(other)
        self.assertEqual([item["name"] for item in workspace.entries()], ["Fixture"])

    def test_opening_a_project_waits_for_another_window_to_save_the_list(self):
        workspace = Workspace(self.root / "config")
        with projects.saving(), mock.patch("vitaforge.core.locks.SAVE_WAIT_SECONDS", 0.05):
            with self.assertRaises(TimeoutError):
                workspace.remember(self.project)

    def test_a_result_is_kept_when_its_temporary_folder_cannot_be_deleted(self):
        job = InspectionJob(self.project.root, "source")
        job.process.wait()
        folder = job.temporary._folder
        self.addCleanup(folder.cleanup)
        with mock.patch.object(folder, "cleanup", side_effect=REFUSED):
            self.assertEqual(job.poll()["kind"], "source")

    def test_a_file_on_a_drive_that_answers_with_an_error_counts_as_missing(self):
        with mock.patch.object(Path, "stat", side_effect=REFUSED):
            self.assertFalse(projects.can_reach(self.root))
        self.assertTrue(projects.can_reach(self.root))

    def test_a_result_with_a_damaged_outcome_has_no_outcome(self):
        good = {"title": "Package build", "data": {"type": "package-build", "verdict": "failed"}}
        self.assertTrue(InspectionService._outcome_label(good))
        for damaged in ({"data": good["data"]}, {**good, "data": {"type": [1], "verdict": "failed"}},
                        {**good, "data": {"type": "package-build", "verdict": [1]}}):
            self.assertEqual(InspectionService._outcome_label(damaged), {})

    def test_damaged_lzma_data_is_an_explained_error(self):
        package = self.root / "damaged.vpk"
        with zipfile.ZipFile(package, "w", zipfile.ZIP_LZMA) as archive:
            archive.writestr("sce_sys/param.sfo", sfo.build({"TITLE_ID": "ABCD12345"}))
            archive.writestr("eboot.bin", bytes(range(256)) * 20)
        data = bytearray(package.read_bytes())
        start = data.index(b"eboot.bin") + len(b"eboot.bin")
        data[start + 9:start + 60] = b"\xff" * 51
        package.write_bytes(data)
        with self.assertRaises(ProjectError):
            emulator.package_identity(package)
