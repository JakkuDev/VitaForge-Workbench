"""Project manifests, attachments, inspection history and recent-project state."""
from __future__ import annotations

import json
import math
import os
import re
import stat
import sys
import tempfile
import uuid
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from .limits import DEFAULT_LIMITS, Limits
from .locks import saving, when_free

SCHEMA = 1
STATE_DIR_NAME = ".vitaforge"
MANIFEST_NAME = "project.json"
REPORTS_DIR_NAME = "reports"
ARTIFACT_KINDS = ("source", "executable", "vpk")
ARTIFACT_LABELS = {
    "source": "Source folder",
    "executable": "Executable",
    "vpk": "VPK package",
}
MAX_RECENT = 8
_JUNCTION = 0xA0000003
REPORT_ID_RX = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[a-z]+-[0-9a-f]{8}$")
_RESERVED_WINDOWS_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


class ProjectError(ValueError):
    """A project could not be created, opened or updated safely."""


class ProjectChanged(ProjectError):
    """Another window changed the project, so what this one holds has to be read again."""


def describe_error(exc: BaseException) -> str:
    """An error in words. Only one nobody foresaw keeps its code name, which a bug report needs."""
    if str(exc) and (isinstance(exc, ProjectError) or isinstance(exc, SystemExit) and isinstance(exc.code, str)):
        return str(exc)
    if isinstance(exc, OSError) and exc.strerror:
        return f"{exc.strerror}: {exc.filename}" if exc.filename else exc.strerror
    return f"Something unexpected went wrong ({type(exc).__name__}: {exc})."


@contextmanager
def _saving():
    try:
        with saving():
            yield
    except TimeoutError as exc:
        raise ProjectError(str(exc)) from exc


def can_reach(path: Path) -> bool:
    """Whether something is there. A drive or share that answers with an error counts as not there."""
    try:
        return path.exists()
    except OSError:
        return False


def is_link(path: Path) -> bool:
    found = path.lstat()  # Path.is_junction needs Python 3.12
    return stat.S_ISLNK(found.st_mode) or getattr(found, "st_reparse_tag", 0) == _JUNCTION


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read_limited_text(path: Path, max_bytes: int, what: str) -> str:
    try:
        size = when_free(path.stat).st_size
    except OSError as exc:
        raise ProjectError(f"Could not read {what}: {exc}") from exc
    if size > max_bytes:
        raise ProjectError(f"{what} is too large to inspect safely ({size} bytes).")
    try:
        with when_free(lambda: path.open("rb")) as handle:
            raw = handle.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ProjectError(f"{what} is too large to inspect safely.")
        return raw.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise ProjectError(f"Could not read {what}: {exc}") from exc


def atomic_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Write in the destination directory, then replace so readers never see half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(temporary)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        when_free(lambda: os.replace(tmp, path))
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _atomic_write_json(path: Path, data: dict) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def validate_project_name(name: str) -> str:
    if not isinstance(name, str):
        raise ProjectError("Project name must be text.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise ProjectError("Project name cannot contain control characters.")
    cleaned = " ".join(name.strip().split())
    if not cleaned:
        raise ProjectError("Project name cannot be empty.")
    if len(cleaned) > 100:
        raise ProjectError("Project name must be 100 characters or fewer.")
    return cleaned


def suggest_folder_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", validate_project_name(name))
    cleaned = cleaned.strip(" .") or "vitaforge-project"
    if cleaned.upper() in _RESERVED_WINDOWS_NAMES:
        cleaned = f"{cleaned}-project"
    return cleaned[:100]


class Project:
    """An opened project directory. `meta` is persisted to .vitaforge/project.json."""

    def __init__(self, root: Path, meta: dict):
        self.root = root
        self.meta = meta

    @property
    def state_dir(self) -> Path:
        return self.root / STATE_DIR_NAME

    @property
    def reports_dir(self) -> Path:
        return self.state_dir / REPORTS_DIR_NAME

    @property
    def manifest_path(self) -> Path:
        return self.state_dir / MANIFEST_NAME

    @property
    def id(self) -> str:
        return self.meta["id"]

    @property
    def name(self) -> str:
        return self.meta["name"]

    @property
    def artifacts(self) -> dict:
        return self.meta.get("artifacts", {})

    @property
    def reports(self) -> list[dict]:
        return self.meta.get("reports", [])


def _validate_manifest(meta: object) -> None:
    if not isinstance(meta, dict):
        raise ProjectError("Project manifest is not a JSON object.")
    if meta.get("schema") != SCHEMA:
        raise ProjectError(f"Unsupported project manifest schema: {meta.get('schema')!r}.")
    if not isinstance(meta.get("id"), str) or not meta["id"]:
        raise ProjectError("Project manifest has no valid id.")
    if not isinstance(meta.get("name"), str) or not meta["name"].strip():
        raise ProjectError("Project manifest has no valid name.")
    if not isinstance(meta.get("artifacts", {}), dict):
        raise ProjectError("Project manifest artifacts must be an object.")
    if not isinstance(meta.get("reports", []), list):
        raise ProjectError("Project manifest reports must be a list.")
    for kind, attachment in meta.get("artifacts", {}).items():
        if kind not in ARTIFACT_KINDS or not isinstance(attachment, dict):
            raise ProjectError(f"Project manifest has an invalid artifact entry: {kind!r}.")
        if not isinstance(attachment.get("path"), str) or not attachment["path"]:
            raise ProjectError(f"Project artifact {kind!r} has no path.")
    for entry in meta.get("reports", []):
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise ProjectError("Project manifest contains an invalid report entry.")
        if not isinstance(entry.get("result_json"), str):
            raise ProjectError("Project manifest report entry has no result path.")
        for field in ("created_at", "kind", "artifact_name"):
            if field in entry and not isinstance(entry[field], str):
                raise ProjectError(f"Project manifest report entry has invalid {field}.")


class ProjectStore:
    def __init__(self, limits: Limits | None = None):
        self.limits = limits or DEFAULT_LIMITS

    def create(self, folder: str | Path, name: str | None = None) -> Project:
        root = Path(folder).expanduser().resolve()
        project_name = validate_project_name(name if name is not None else root.name)
        if root.exists():
            if not root.is_dir():
                raise ProjectError("The project location is not a folder.")
            try:
                if any(root.iterdir()):
                    raise ProjectError("Choose a new or empty folder for the project.")
            except OSError as exc:
                raise ProjectError(f"Could not inspect the project folder: {exc}") from exc
        else:
            try:
                root.mkdir(parents=True)
            except OSError as exc:
                raise ProjectError(f"Could not create the project folder: {exc}") from exc

        now = utc_now()
        meta = {
            "schema": SCHEMA,
            "id": uuid.uuid4().hex,
            "name": project_name,
            "created_at": now,
            "updated_at": now,
            "artifacts": {},
            "reports": [],
        }
        project = Project(root, meta)
        try:
            project.reports_dir.mkdir(parents=True, exist_ok=True)
            # Keep personal local state out of version control if the project lives in a repo.
            ignore = project.state_dir / ".gitignore"
            if not ignore.exists():
                atomic_write_text(ignore, "*\n")
            self.save(project, touch=False)
        except OSError as exc:
            raise ProjectError(f"Could not initialise the project: {exc}") from exc
        return project

    def open(self, folder: str | Path) -> Project:
        root = Path(folder).expanduser().resolve()
        try:
            if not root.is_dir():
                raise ProjectError("That folder does not exist.")
        except OSError as exc:
            raise ProjectError(f"Could not open the project folder: {exc}") from exc
        manifest_path = root / STATE_DIR_NAME / MANIFEST_NAME
        try:
            # Read at once: is_file() can say no while another window is replacing the file.
            text = _read_limited_text(manifest_path, self.limits.max_manifest_bytes, "project manifest")
        except ProjectError as exc:
            if not isinstance(exc.__cause__, (FileNotFoundError, NotADirectoryError)):
                raise
            raise ProjectError(
                "That folder is not a VitaForge project. Open the folder that contains .vitaforge/project.json, "
                "or create a new project."
            ) from exc
        try:
            meta = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProjectError(f"Project manifest is not valid JSON: {exc}") from exc
        _validate_manifest(meta)
        return Project(root, meta)

    @staticmethod
    def saving():
        """Hold this from reading a project file until it is written back, so that another window's change in
        between is not lost. It cannot be nested."""
        return _saving()

    def save(self, project: Project, touch: bool = True) -> None:
        candidate = deepcopy(project.meta)
        _validate_manifest(candidate)
        if touch:
            candidate["updated_at"] = utc_now()
        text = json.dumps(candidate, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        if len(text.encode("utf-8")) > self.limits.max_manifest_bytes:
            raise ProjectError("Project manifest limit reached; existing history is preserved. No new changes were saved.")
        atomic_write_text(project.manifest_path, text)
        project.meta = candidate

    def attach(self, project: Project, kind: str, path: str | Path) -> dict:
        if kind not in ARTIFACT_KINDS:
            raise ProjectError(f"Unknown artifact kind: {kind!r}.")
        target = Path(path).expanduser().resolve()
        if kind == "source":
            if not target.is_dir():
                raise ProjectError("The source attachment must be a folder.")
        elif not target.is_file():
            raise ProjectError(f"The {ARTIFACT_LABELS[kind].lower()} attachment must be a file.")
        attachment = {"path": str(target), "attached_at": utc_now()}
        # Start from what is on disk: another window may have added inspections since this one opened it.
        with self.saving():
            candidate = self.open(project.root)
            if candidate.id != project.id:
                raise ProjectChanged("Another project is now in this folder.")
            candidate.meta.setdefault("artifacts", {})[kind] = attachment
            self.save(candidate)
        project.meta = candidate.meta
        return attachment

    def get_artifact(self, project: Project, kind: str) -> Path | None:
        attachment = project.artifacts.get(kind)
        return Path(attachment["path"]) if attachment else None

    def add_report(self, project: Project, entry: dict) -> None:
        """Add to the history of a project that was just read from disk, inside the same saving() block."""
        candidate = Project(project.root, deepcopy(project.meta))
        candidate.meta.setdefault("reports", []).append(entry)
        self.save(candidate)
        project.meta = candidate.meta

    def report_entry(self, project: Project, report_id: str) -> dict:
        for entry in project.reports:
            if entry.get("id") == report_id:
                return entry
        raise ProjectError("That inspection result is not part of this project.")

    def report_paths(self, project: Project, report_id: str) -> dict[str, Path]:
        if not isinstance(report_id, str) or not REPORT_ID_RX.match(report_id):
            raise ProjectError("Invalid inspection id.")
        entry = self.report_entry(project, report_id)
        base = project.reports_dir.resolve()
        out = {}
        for field in ("result_json", "report_markdown", "report_text"):
            relative = entry.get(field)
            if not isinstance(relative, str) or not relative:
                raise ProjectError(f"Inspection entry is missing {field}.")
            candidate = (project.state_dir / relative).resolve()
            if not candidate.is_relative_to(base):
                raise ProjectError("Inspection path escapes the project report folder.")
            out[field] = candidate
        return out

    def load_result(self, project: Project, report_id: str) -> dict:
        path = self.report_paths(project, report_id)["result_json"]
        return self.read_snapshot(path, report_id)

    def read_snapshot(self, path: Path, report_id: str) -> dict:
        try:
            if not path.is_file():
                raise ProjectError("The saved inspection result is missing.")
        except PermissionError as exc:
            raise ProjectError("VitaForge is not allowed to open this saved result. It is in a folder that your "
                               f"account cannot read: {path.parent}") from exc
        except OSError as exc:
            raise ProjectError(f"Could not read the saved inspection result: {exc}") from exc
        text = _read_limited_text(path, self.limits.max_report_bytes, "inspection result")
        try:
            result = json.loads(text, parse_float=_finite_number, parse_constant=_finite_number)
        except (ValueError, RecursionError) as exc:
            raise ProjectError(f"Saved inspection result is not valid JSON: {exc}") from exc
        if not isinstance(result, dict) or result.get("id") != report_id:
            raise ProjectError("Saved inspection result does not match its history entry.")
        if (result.get("schema") != SCHEMA or result.get("kind") not in ARTIFACT_KINDS
                or result.get("status") not in ("complete", "error")):
            raise ProjectError("Saved inspection result has invalid metadata.")
        artifact = result.get("artifact")
        if not isinstance(artifact, dict) or any(
            not isinstance(artifact.get(field), str) for field in ("name", "path")
        ):
            raise ProjectError("Saved inspection result has an invalid artifact.")
        for field in ("created_at", "summary", "details_text"):
            if not isinstance(result.get(field), str):
                raise ProjectError(f"Saved inspection result has invalid {field}.")
        for field in ("blockers", "limitations"):
            entries = result.get(field)
            if not isinstance(entries, list) or any(not isinstance(item, str) for item in entries):
                raise ProjectError(f"Saved inspection result has invalid {field}.")
        for field, keys in (
            ("findings", ("severity", "category", "message")),
            ("capabilities", ("level", "name", "detail")),
        ):
            entries = result.get(field)
            if not isinstance(entries, list) or any(
                not isinstance(item, dict) or any(not isinstance(item.get(key), str) for key in keys)
                for item in entries
            ):
                raise ProjectError(f"Saved inspection result has invalid {field}.")
        return result


def _finite_number(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("Non-finite numbers are unsupported.")
    return number


def default_config_dir() -> Path:
    override = os.environ.get("VITAFORGE_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / "VitaForge"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "VitaForge"
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "vitaforge"


class Workspace:
    """Desktop-only recent-project list. Project data stays inside each project folder.

    A project keeps its place when it is opened again; new ones go on top, and `opened_at` says which was last.
    """

    def __init__(self, config_dir: str | Path | None = None, limits: Limits | None = None):
        self.limits = limits or DEFAULT_LIMITS
        self.config_dir = Path(config_dir).expanduser() if config_dir else default_config_dir()
        self.path = self.config_dir / "workspace.json"

    def _key(self, path: str | Path) -> str:
        return os.path.normcase(os.path.normpath(str(Path(path).expanduser().resolve())))

    def _load(self, must_read: bool = False) -> dict:
        """The saved list, or an empty one. With `must_read`, a list that is there but cannot be read is an error."""
        try:
            size = when_free(self.path.stat).st_size
            if size > self.limits.max_workspace_bytes:
                raise ProjectError("Recent-project state is too large.")
            data = json.loads(when_free(lambda: self.path.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return {"schema": SCHEMA, "recent": []}
        except (OSError, UnicodeError, json.JSONDecodeError, ProjectError) as exc:
            if must_read and isinstance(exc, OSError):
                raise
            return {"schema": SCHEMA, "recent": []}
        if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("recent"), list):
            return {"schema": SCHEMA, "recent": []}
        recent = []
        for item in data["recent"]:
            if isinstance(item, dict) and isinstance(item.get("path"), str) and item["path"]:
                recent.append({
                    "path": item["path"],
                    "name": str(item.get("name") or Path(item["path"]).name),
                    "opened_at": str(item.get("opened_at") or ""),
                })
        return {"schema": SCHEMA, "recent": recent[:MAX_RECENT]}

    def _save(self, data: dict) -> None:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(self.path, data)

    def remember(self, project: Project) -> None:
        with saving():  # another window may be adding to the same list
            self._remember(project)

    def _remember(self, project: Project) -> None:
        data = self._load(must_read=True)  # saving over a list that could not be read would empty it
        key = self._key(project.root)
        # Finer than utc_now(): two projects can be opened within a second.
        opened = {"path": str(project.root), "name": project.name,
                  "opened_at": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")}
        recent = data["recent"]
        place = next((n for n, item in enumerate(recent) if self._key(item["path"]) == key), None)
        if place is None:
            if len(recent) == MAX_RECENT:
                recent.remove(min(reversed(recent), key=lambda item: item["opened_at"]))
            recent.insert(0, opened)
        else:
            recent[place] = opened
        self._save(data)

    def forget(self, path: str | Path) -> None:
        """Take a project off the list. Its folder, which may be gone, is not touched."""
        with saving():
            data = self._load(must_read=True)
            key = self._key(path)
            data["recent"] = [item for item in data["recent"]
                              if item["path"] != str(path) and self._key(item["path"]) != key]
            self._save(data)

    def entries(self) -> list[dict]:
        out = []
        for item in self._load()["recent"]:
            folder = Path(item["path"])
            out.append({
                **deepcopy(item),
                "exists": can_reach(folder / STATE_DIR_NAME / MANIFEST_NAME),
            })
        return out

    def clear(self) -> None:
        self._save({"schema": SCHEMA, "recent": []})


def load_toml_config(project: Project, limits: Limits | None = None) -> tuple[dict, str | None]:
    """Read an optional upstream-compatible vita.toml from the project root."""
    lim = limits or DEFAULT_LIMITS
    path = project.root / "vita.toml"
    if not path.exists():
        return {}, None
    if not path.is_file():
        return {}, "vita.toml is not a regular file; project cross-checks were skipped."
    try:
        if path.stat().st_size > lim.max_config_bytes:
            return {}, "vita.toml is above the local inspection size limit; cross-checks were skipped."
        import tomllib
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        return {}, f"vita.toml could not be read ({exc}); project cross-checks were skipped."
    if not isinstance(data, dict):
        return {}, "vita.toml did not contain a configuration table; cross-checks were skipped."
    return data, None
