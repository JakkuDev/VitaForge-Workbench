"""Persist inspection runs as JSON, Markdown and text snapshots."""
from __future__ import annotations

import json
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .emulator import VERDICTS as TEST_VERDICTS
from .packaging import VERDICTS as BUILD_VERDICTS
from .inspections import KIND_LABELS, run_inspection
from .limits import DEFAULT_LIMITS, Limits
from .locks import when_free
from .projects import (
    ARTIFACT_LABELS, REPORT_ID_RX, Project, ProjectChanged, ProjectError, ProjectStore, _read_limited_text, atomic_write_text, utc_now,
)
from .reports import render_markdown, render_text

_EVIDENCE_NAME = re.compile(r"[a-z0-9][a-z0-9-]*\.(png|log)")
MAX_ENTRY_SUMMARY = 500
MAX_EVIDENCE_BYTES = 64 * 1024 * 1024


def _report_id(kind: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{kind}-{uuid.uuid4().hex[:8]}"


def artifact_metadata(kind: str, path: Path) -> dict:
    try:
        stat = path.stat()
        size = stat.st_size if path.is_file() else None
        modified_ns = stat.st_mtime_ns
        modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    except OSError:
        size, modified, modified_ns = None, None, None
    return {
        "kind": kind,
        "path": str(path),
        "name": path.name,
        "size": size,
        "modified_at": modified,
        "modified_ns": modified_ns,
    }


class InspectionService:
    def __init__(self, store: ProjectStore, limits: Limits | None = None):
        self.store = store
        self.limits = limits or DEFAULT_LIMITS

    def run(self, project: Project, kind: str) -> dict:
        result = self.inspect(project, kind)
        self.save_snapshot(project, result)
        return result

    def inspect(self, project: Project, kind: str) -> dict:
        artifact = self.store.get_artifact(project, kind)
        if artifact is None:
            raise ProjectError(f"No {KIND_LABELS.get(kind, kind).lower()} is attached to this project.")
        report_id = _report_id(kind)
        created_at = utc_now()
        before = artifact_metadata(kind, artifact)
        outcome = run_inspection(kind, artifact, limits=self.limits, project=project)
        after = artifact_metadata(kind, artifact)
        result = {
            "schema": 1,
            "id": report_id,
            "kind": kind,
            "created_at": created_at,
            "artifact": before,
            "artifact_after": after,
            "status": outcome["status"],
            "error": outcome.get("error"),
            "summary": outcome["summary"],
            "blockers": outcome["blockers"],
            "findings": outcome["findings"],
            "capabilities": outcome["capabilities"],
            "details_text": outcome["details_text"],
            "limitations": outcome["limitations"],
            "data": outcome["data"],
        }

        if before != after:
            result["limitations"] = [*result["limitations"], "Artifact metadata changed during inspection; results may describe an earlier version."]
        return result

    @staticmethod
    def _outcome_label(result: dict) -> dict:
        data = result.get("data")
        if not isinstance(data, dict) or not all(
                isinstance(value, str) for value in (data.get("type"), data.get("verdict"), result.get("title"))):
            return {}
        verdicts = {"emulator-test": TEST_VERDICTS, "package-build": BUILD_VERDICTS}.get(data.get("type"), {})
        label = verdicts.get(data.get("verdict"))
        return {"run_title": result["title"], "run_outcome": label} if label else {}

    @staticmethod
    def _entry(result: dict) -> dict:
        report_id = result["id"]
        relative_dir = Path("reports") / report_id
        return {
            **InspectionService._outcome_label(result),
            "id": report_id,
            "kind": result["kind"],
            "created_at": result["created_at"],
            "status": result["status"],
            # The full text is in result.json; a long one here would use up the project file's size limit.
            "summary": result["summary"][:MAX_ENTRY_SUMMARY],
            "artifact_name": result["artifact"]["name"],
            "artifact_path": result["artifact"]["path"],
            "blocker_count": len(result["blockers"]),
            "warning_count": sum(1 for item in result["findings"] if item.get("severity") == "warning"),
            "result_json": str(relative_dir / "result.json"),
            "report_markdown": str(relative_dir / "report.md"),
            "report_text": str(relative_dir / "report.txt"),
        }

    def save_snapshot(self, project: Project, result: dict, files: dict[str, bytes] | None = None) -> None:
        """Save a result, plus optional evidence files (screenshots and logs) in the same folder."""
        files = files or {}
        if (any(not _EVIDENCE_NAME.fullmatch(name) for name in files)
                or sum(map(len, files.values())) > MAX_EVIDENCE_BYTES):
            raise ProjectError("Evidence files have unsupported names or are too large.")
        entry = self._entry(result)
        report_id = entry["id"]
        if not REPORT_ID_RX.fullmatch(report_id):
            raise ProjectError("Invalid inspection id.")
        kind, inspected = entry["kind"], Path(entry["artifact_path"])
        with self.store.saving():  # an early look, before anything is written
            self._check_unchanged(project, self.store.open(project.root), kind, inspected)
        try:
            payloads = {
                "result.json": json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                "report.md": render_markdown(result),
                "report.txt": render_text(result),
            }
            if any(len(text.encode("utf-8")) > min(self.limits.max_report_bytes, self.store.limits.max_report_bytes) for text in payloads.values()):
                raise ProjectError("Inspection report exceeds the local report size limit.")
            project.reports_dir.mkdir(parents=True, exist_ok=True)
            # Not tempfile: on Windows its folders are closed to all but their owner and administrators, and a result
            # keeps that when it is moved into place. Saved as administrator, it could not be opened without.
            pending = project.reports_dir / f".pending-{uuid.uuid4().hex}"
            pending.mkdir()
            try:
                staged = pending / report_id
                staged.mkdir()
                for name, text in payloads.items():
                    atomic_write_text(staged / name, text)
                for name, content in files.items():
                    (staged / name).write_bytes(content)
                with self.store.saving():
                    fresh = self.store.open(project.root)
                    self._check_unchanged(project, fresh, kind, inspected)
                    report_dir = fresh.reports_dir / report_id
                    if report_dir.exists():
                        raise ProjectError("Inspection report id collision.")
                    when_free(lambda: staged.rename(report_dir))
                    try:
                        self.store.add_report(fresh, entry)
                    except BaseException:
                        # Return only this newly created snapshot to the pending folder.
                        when_free(lambda: report_dir.rename(staged))
                        raise
            finally:
                shutil.rmtree(pending, ignore_errors=True)
        except OSError as exc:
            raise ProjectError(f"Could not save the inspection snapshot: {exc}") from exc
        project.meta = fresh.meta

    def _check_unchanged(self, project: Project, fresh: Project, kind: str, inspected: Path) -> None:
        if fresh.id != project.id:
            raise ProjectChanged("Another project is now in this folder, so this result was not saved.")
        if (fresh.artifacts.get(kind) != project.artifacts.get(kind)
                or self.store.get_artifact(fresh, kind) != inspected):
            raise ProjectChanged(
                f"The attachment \"{ARTIFACT_LABELS[kind]}\" was changed while this was running, probably in another "
                "VitaForge window, so this result was not saved.")

    def recover_snapshot(self, project: Project, folder: Path) -> dict:
        with self.store.saving():
            fresh = self.store.open(project.root)
            if fresh.id != project.id:
                raise ProjectChanged("Another project is now in this folder.")
            base = fresh.reports_dir.resolve()
            if (fresh.reports_dir.is_symlink() or folder.is_symlink()
                    or folder.resolve().parent != base or not REPORT_ID_RX.fullmatch(folder.name)):
                raise ProjectError("Select a finalized snapshot directly inside this project's reports folder.")
            if any(entry["id"] == folder.name for entry in fresh.reports):
                raise ProjectError("This snapshot is already in project history.")
            for name in ("result.json", "report.md", "report.txt"):
                path = folder / name
                if path.is_symlink() or not path.is_file():
                    raise ProjectError("The snapshot is incomplete.")
                if name != "result.json":
                    text = _read_limited_text(path, self.store.limits.max_report_bytes, "snapshot file")
                    if not text.strip():
                        raise ProjectError("The snapshot is incomplete.")
            result = self.store.read_snapshot(folder / "result.json", folder.name)
            entry = self._entry(result)
            self.store.add_report(fresh, entry)
            project.meta = fresh.meta
        return result
