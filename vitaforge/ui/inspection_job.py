"""Run the read-only inspection worker with a deadline and explicit cancellation."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic

from ..core.limits import DEFAULT_LIMITS
from ..core.projects import ProjectError, _read_limited_text

ROOT = Path(__file__).resolve().parents[2]
INSPECTION_TIMEOUT_SECONDS = 120


class InspectionJob:
    def __init__(self, project_root: Path, kind: str, timeout: float = INSPECTION_TIMEOUT_SECONDS):
        self.temporary = tempfile.TemporaryDirectory(prefix="vitaforge-inspection-")
        self.output = Path(self.temporary.name) / "outcome.json"
        self.deadline = monotonic() + timeout
        self.cancel_reason = None
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "vitaforge.core.worker", str(project_root), kind, str(self.output)],
                cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except BaseException:
            self.temporary.cleanup()
            raise

    def cancel(self, reason: str = "Inspection canceled.") -> None:
        if self.cancel_reason is None:
            if self.process.poll() is None:
                self.process.kill()
            self.cancel_reason = reason

    def poll(self) -> dict | None:
        code = self.process.poll()
        if code is None:
            if monotonic() >= self.deadline:
                self.cancel("Inspection timed out.")
            return None
        try:
            if self.cancel_reason:
                raise ProjectError(self.cancel_reason)
            if code:
                raise ProjectError(f"Inspection worker exited unexpectedly ({code}).")
            try:
                payload = json.loads(_read_limited_text(
                    self.output, DEFAULT_LIMITS.max_report_bytes, "inspection outcome",
                ))
            except (json.JSONDecodeError, ProjectError) as exc:
                raise ProjectError("Inspection worker did not produce a valid result.") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
                error = payload.get("error") if isinstance(payload, dict) else None
                raise ProjectError(str(error or "Inspection worker returned no result."))
            return payload["result"]
        finally:
            self.temporary.cleanup()
