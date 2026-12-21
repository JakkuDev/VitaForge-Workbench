import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from vitaforge.core.projects import ProjectError, ProjectStore
from vitaforge.core.service import InspectionService
from vitaforge.tests.helpers import make_source
from vitaforge.ui.inspection_job import InspectionJob


class InspectionJobTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.store = ProjectStore()
        self.project = self.store.create(root / "project", "Fixture")
        self.source = make_source(root / "source")
        self.store.attach(self.project, "source", self.source)

    def make_job(self):
        job = InspectionJob(self.project.root, "source")
        self.addCleanup(job.temporary.cleanup)
        self.addCleanup(self.stop_if_running, job)
        return job

    @staticmethod
    def stop_if_running(job):
        if job.process.poll() is None:
            job.process.kill()
            job.process.wait(timeout=5)

    def test_worker_result_has_no_side_effect_until_parent_saves(self):
        job = self.make_job()
        job.process.wait(timeout=15)
        result = job.poll()
        self.assertEqual(result["status"], "complete")
        self.assertFalse(job.output.exists())
        self.assertEqual(self.store.open(self.project.root).reports, [])
        InspectionService(self.store).save_snapshot(self.project, result)
        self.assertEqual(self.store.open(self.project.root).reports[0]["id"], result["id"])

    def test_cancellation_discards_results_and_preserves_manifest(self):
        job = self.make_job()
        job.cancel()
        job.process.wait(timeout=10)
        with self.assertRaisesRegex(ProjectError, "canceled"):
            job.poll()
        self.assertFalse(job.output.parent.exists())
        self.assertEqual(list(self.project.reports_dir.iterdir()), [])

    def test_deadline_kills_then_waits_for_worker_exit(self):
        process = Mock()
        process.poll.side_effect = [None, None, -1]
        with patch("vitaforge.ui.inspection_job.subprocess.Popen", return_value=process):
            job = InspectionJob(self.project.root, "source", timeout=0)
        self.addCleanup(job.temporary.cleanup)
        self.assertIsNone(job.poll())
        self.assertTrue(job.output.parent.exists())
        process.kill.assert_called_once()
        with self.assertRaisesRegex(ProjectError, "timed out"):
            job.poll()
        self.assertFalse(job.output.parent.exists())

    def test_worker_reports_project_error(self):
        job = InspectionJob(self.project.root, "vpk")
        self.addCleanup(job.temporary.cleanup)
        self.addCleanup(self.stop_if_running, job)
        job.process.wait(timeout=15)
        with self.assertRaisesRegex(ProjectError, "No vpk package"):
            job.poll()
        self.assertEqual(self.project.reports, [])

    def test_worker_crash_reports_error_and_cleans_temp(self):
        process = Mock()
        process.poll.return_value = 2
        with patch("vitaforge.ui.inspection_job.subprocess.Popen", return_value=process):
            job = InspectionJob(self.project.root, "source")
        self.addCleanup(job.temporary.cleanup)
        with self.assertRaisesRegex(ProjectError, "exited unexpectedly"):
            job.poll()
        self.assertFalse(job.output.parent.exists())
