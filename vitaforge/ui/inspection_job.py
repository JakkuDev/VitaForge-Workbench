"""Run the read-only inspection worker with a deadline and explicit cancellation."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from time import monotonic

from ..builder.command import SCRIPT, build_command, linux_path, wsl_distribution
from ..core.ai_changes import AiChanges
from ..core.emulator import (ANSWER_FILE, FINISHING, INSTALL_FILE, START_TIMEOUT_SECONDS, STOP_FILE,
                             awake_clock)
from ..core.job_folder import JobFolder
from ..core.limits import DEFAULT_LIMITS
from ..core.locks import when_free
from ..core.port_draft import ADDED_SETTINGS, draft_folder, draft_identity
from ..core.projects import ProjectError, _read_limited_text, atomic_write_text

ROOT = Path(__file__).resolve().parents[2]
INSPECTION_TIMEOUT_SECONDS = 120


class InspectionJob:
    label = "Inspection"

    def __init__(self, project_root: Path, kind: str, timeout: float = INSPECTION_TIMEOUT_SECONDS):
        self.temporary = JobFolder()
        self.output = Path(self.temporary.name) / "outcome.json"
        self.clock = self.new_clock()
        self.deadline = self.clock() + timeout
        self.cancel_reason = None
        try:
            self.process = subprocess.Popen(
                self.command(project_root, kind),
                cwd=ROOT, stdin=subprocess.PIPE,  # never written to: it closes when the app goes, stopping the worker
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except BaseException:
            self.temporary.cleanup()
            raise

    def new_clock(self):
        """What the job's time limits are measured with."""
        return monotonic

    def exit_message(self, code: int) -> str:
        return f"{self.label} worker exited unexpectedly ({code})."

    def canceled_message(self) -> str:
        return self.cancel_reason

    def command(self, project_root: Path, kind: str) -> list[str]:
        return [sys.executable, "-m", "vitaforge.core.worker", str(project_root), kind, str(self.output)]

    def collect(self) -> None:
        """Hook for subclasses to keep files before the temporary folder is removed."""

    def cancel(self, reason: str | None = None) -> None:
        if self.cancel_reason is None:
            if self.process.poll() is None:
                self.process.kill()
            self.cancel_reason = reason or f"{self.label} canceled."

    def poll(self) -> dict | None:
        code = self.process.poll()
        if code is None:
            if self.clock() >= self.deadline:
                self.cancel(f"{self.label} timed out.")
            return None
        try:
            if self.cancel_reason:
                raise ProjectError(self.canceled_message())
            if code:
                raise ProjectError(self.exit_message(code))
            try:
                payload = json.loads(_read_limited_text(
                    self.output, DEFAULT_LIMITS.max_report_bytes, "inspection outcome",
                ))
            except (json.JSONDecodeError, ProjectError) as exc:
                raise ProjectError("Inspection worker did not produce a valid result.") from exc
            if not isinstance(payload, dict) or not isinstance(payload.get("result"), dict):
                error = payload.get("error") if isinstance(payload, dict) else None
                raise ProjectError(str(error or "Inspection worker returned no result."))
            self.collect()
            return payload["result"]
        finally:
            self.close_input()
            self.temporary.cleanup()

    def close_input(self) -> None:
        try:
            self.process.stdin.close()
        except OSError:
            pass


EVIDENCE_PATTERNS = ("shot-*.png", "vita3k.log")


class _AskedToStop(InspectionJob):
    """A worker that is asked to stop and given time to do it, then killed."""

    CANCEL_GRACE_SECONDS: float
    kill_at: float | None = None

    def ask_to_stop(self) -> None:
        raise NotImplementedError

    def cancel(self, reason: str | None = None) -> None:
        if self.cancel_reason is None:
            self.ask_to_stop()
            self.cancel_reason = reason or f"{self.label} canceled."
            self.kill_at = self.clock() + self.CANCEL_GRACE_SECONDS

    def poll(self) -> dict | None:
        now = self.clock()  # read on every poll, so that an awake clock keeps counting
        if self.kill_at is not None and now >= self.kill_at and self.process.poll() is None:
            self.process.kill()
        return super().poll()


class EmulatorJob(_AskedToStop):
    """A test run. The worker finishes an install before closing Vita3K; killing it also closes Vita3K."""

    label = "Emulator test"
    # Well beyond what the worker needs after an install. During one, both limits keep starting again.
    CANCEL_GRACE_SECONDS = START_TIMEOUT_SECONDS + 60

    def __init__(self, project_root: Path, steps: str, timeout: float):
        self.steps = steps
        self.files: dict[str, bytes] = {}
        self.timeout, self._beat = timeout, ""
        self._question = self._answered = 0
        super().__init__(project_root, "vpk", timeout)

    def new_clock(self):
        return awake_clock(monotonic)  # a PC that was asleep has not used up the test's time

    def poll(self) -> dict | None:
        beat = _read(self.output.with_name(INSTALL_FILE))
        if beat and beat != self._beat:  # the worker is still waiting on an install, which is not cut off
            self._beat = beat
            question = beat.partition(" ")[2]
            self._question = int(question) if question.isdigit() else 0
            self.deadline = self.clock() + self.timeout
            if self.kill_at is not None:
                self.kill_at = self.clock() + self.CANCEL_GRACE_SECONDS
        return super().poll()

    def pending_question(self) -> int | None:
        """The number of the question the worker is waiting on the user to answer, if any."""
        return self._question if self._question and self._question != self._answered else None

    def answer(self, question: int, close: bool) -> None:
        if question != self.pending_question():
            return  # the install moved again, or this was already answered
        atomic_write_text(self.output.with_name(ANSWER_FILE), f"{question} {'close' if close else 'wait'}")
        self._answered = question

    def canceled_message(self) -> str:
        """Why it stopped, and whatever the worker had to add about the installed copy."""
        try:
            said = json.loads(_read_limited_text(self.output, DEFAULT_LIMITS.max_report_bytes, "test outcome"))
            added = str(said["error"]).partition("test canceled.")[2]
        except (ValueError, KeyError, TypeError, ProjectError):
            added = ""  # it was killed, or finished without writing anything
        return self.cancel_reason + added

    def ask_to_stop(self) -> None:
        self.output.with_name(STOP_FILE).write_text("stop", encoding="utf-8")

    def stopping_status(self) -> str:
        progress = self.progress()
        if progress.startswith("Closing"):
            return progress
        return "Closing Vita3K…" if progress.startswith("Step ") else FINISHING

    def command(self, project_root: Path, kind: str) -> list[str]:
        steps_file = self.output.with_name("steps.txt")
        steps_file.write_text(self.steps, encoding="utf-8")
        return [sys.executable, "-m", "vitaforge.emu.worker", str(project_root), str(steps_file), str(self.output)]

    def collect(self) -> None:
        for pattern in EVIDENCE_PATTERNS:
            for path in sorted(self.output.parent.glob(pattern)):
                self.files[path.name] = path.read_bytes()

    def progress(self) -> str:
        return _progress(self.output)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")[:200]
    except (OSError, UnicodeError):
        return ""


def _progress(output: Path) -> str:
    return _read(output.with_name("progress.txt"))


class BuildJob(_AskedToStop):
    """A VitaSDK build. Closing the builder's standard input stops it, inside WSL too."""

    label = "Build"
    CANCEL_GRACE_SECONDS = 15

    def __init__(self, project_root: Path, source: Path, timeout: float = 125 * 60):
        self.changes = AiChanges(project_root, source)
        self.project_root, self.source = Path(project_root), Path(source)
        self.files: dict[str, bytes] = {}
        self.package_path: str | None = None
        self.distribution: str | None = None
        super().__init__(project_root, "source", timeout)

    def command(self, project_root: Path, kind: str) -> list[str]:
        request = self.output.with_name("request.json")
        windows = os.name == "nt"
        convert = linux_path if windows else str
        folder = draft_folder(self.source)
        overlay = self.project_root / folder
        has_build_file = (overlay / "CMakeLists.txt").is_file()
        if windows:
            self.distribution = wsl_distribution([self.source, overlay, SCRIPT, request])
        request.write_text(json.dumps({
            "draft_identity": draft_identity(self.project_root, self.source),
            "source": convert(self.source), "out": convert(self.output.parent),
            "overlay": convert(overlay) if overlay.is_dir() else None, "draft": not has_build_file,
            "draft_folder": folder,
            "changes": convert(self.changes.files) if self.changes.was else None,
            "build_additions": self.changes.build_additions(),
        }), encoding="utf-8")
        return build_command(request, windows, paths=[self.source, overlay])

    def exit_message(self, code: int) -> str:
        named = f" ({self.distribution})" if self.distribution else ""
        where = f"in WSL{named}. Check that WSL and python3 work there" if os.name == "nt" else "with this Python"
        return f"The build could not be run {where} (exit code {code})."

    def ask_to_stop(self) -> None:
        self.close_input()

    def collect(self) -> None:
        """Keep the log and move a built package into the project before the job folder is removed."""
        folder = self.output.parent
        log = folder / "vita-build.log"
        if log.is_file():
            self.files[log.name] = log.read_bytes()
        draft = folder / "draft-CMakeLists.txt"
        if draft.is_file():  # kept even if the build failed, so it can be edited
            try:
                kept = self.project_root / draft_folder(self.source)
                added = folder / "draft-files"
                # The build file last: once it is there the draft is taken to be complete.
                for file in [*sorted(p for p in added.rglob("*") if p.is_file()), draft]:
                    name = "CMakeLists.txt" if file == draft else file.relative_to(added).as_posix()
                    target = kept / name
                    # The added code is VitaForge's: an old copy would keep its faults. The rest is kept.
                    if not target.exists() or name not in ("CMakeLists.txt", ADDED_SETTINGS):
                        atomic_write_text(target, file.read_text(encoding="utf-8"))
            except OSError as exc:
                raise ProjectError(f"The draft build file could not be saved: {exc}") from exc
        package = folder / "package.vpk"
        if not package.is_file():
            return
        digest = hashlib.sha256()
        with package.open("rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "-", self.source.name).strip("-.")[:60] or "package"
        target = self.project_root / "packages" / f"{stem}-{digest.hexdigest()[:12]}.vpk"
        try:
            target.parent.mkdir(exist_ok=True)
            if not target.exists():
                partial = target.with_suffix(".partial")
                shutil.copyfile(package, partial)
                when_free(lambda: os.replace(partial, target))
        except OSError as exc:
            raise ProjectError(f"The package was built but could not be saved: {exc}") from exc
        self.package_path = str(target)

    def progress(self) -> str:
        return _progress(self.output)
