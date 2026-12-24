"""Build a copy of a source folder with VitaSDK. Runs under Linux or WSL, started by the desktop app.

Usage: linux_build.py <request.json>

The request names the source folder and an output folder. Closing standard input cancels the build,
so it also stops if the app that started it goes away. The build runs the project's own CMake
scripts; it is only started after the user confirms.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP_ROOT / "vendor"), str(APP_ROOT.parent)]

from vita_porter import build as porter_build  # noqa: E402

from vitaforge.core import port_draft  # noqa: E402
from vitaforge.core.projects import describe_error  # noqa: E402

PORTER_REVISION = "a407847"
MAX_FILES = 50_000
MAX_BYTES = 2 * 1024 ** 3
SKIP_DIRS = {".git", ".vitaforge"}
STOP_LIMIT_SECONDS = 60


class Canceled(Exception):
    """The app asked the build to stop."""


def _descendants(root: int) -> list[int]:
    children: dict[int, list[int]] = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path("/proc", entry, "stat").read_text(encoding="utf-8", errors="replace")
            parent = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        children.setdefault(parent, []).append(int(entry))
    found, pending = [], [root]
    while pending:
        for child in children.get(pending.pop(), []):
            found.append(child)
            pending.append(child)
    return found


def _cancel_when_input_closes(finished: threading.Event) -> threading.Event:
    """Watch for the app closing our input. The build then removes its own folder: deleting it from here
    would race with a copy still being written."""
    canceled = threading.Event()

    def watch():
        sys.stdin.buffer.read()
        canceled.set()
        give_up = time.monotonic() + STOP_LIMIT_SECONDS
        while True:  # until the build has unwound, including compilers it started meanwhile
            for pid in reversed(_descendants(os.getpid())):
                try:
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            if finished.wait(0.2) or time.monotonic() >= give_up:
                break
        os._exit(3)

    threading.Thread(target=watch, daemon=True).start()
    return canceled


def find_sdk() -> Path | None:
    for candidate in (os.environ.get("VITASDK"), "~/vitasdk", "/usr/local/vitasdk"):
        if candidate:
            path = Path(candidate).expanduser()
            if (path / "bin" / "arm-vita-eabi-gcc").exists():
                return path
    return None


def copy_source(source: Path, target: Path, canceled: threading.Event | None = None) -> dict:
    """Copy regular files only, without following links, and hash what was copied."""
    digest = hashlib.sha256()
    files = size = skipped_links = 0
    pending = [Path()]

    def check():
        if canceled is not None and canceled.is_set():
            raise Canceled

    while pending:
        check()
        relative = pending.pop()
        (target / relative).mkdir(exist_ok=True)
        with os.scandir(source / relative) as listing:
            entries = sorted(listing, key=lambda entry: entry.name)
        for entry in entries:
            check()
            name = entry.name
            if entry.is_dir(follow_symlinks=False):
                if name not in SKIP_DIRS and not name.startswith("build-vita"):
                    pending.append(relative / name)
                continue
            if not entry.is_file(follow_symlinks=False):
                skipped_links += 1
                continue
            status = entry.stat(follow_symlinks=False)
            files += 1
            size += status.st_size
            if files > MAX_FILES or size > MAX_BYTES:
                raise ValueError("The source folder is too large to build (over 50,000 files or 2 GiB).")
            content = hashlib.sha256()
            with open(entry.path, "rb") as incoming, open(target / relative / name, "wb") as outgoing:
                for block in iter(lambda: incoming.read(1 << 20), b""):
                    check()
                    content.update(block)
                    outgoing.write(block)
            os.chmod(target / relative / name, status.st_mode & 0o777 | 0o600)
            digest.update(f"{(relative / name).as_posix()}\0{content.hexdigest()}\n".encode("utf-8", "surrogateescape"))
    return {"files": files, "bytes": size, "sha256": digest.hexdigest(), "skipped_links": skipped_links}


def prefix_map_options(config: dict, project: Path) -> list[str]:
    """Keep the temporary folder out of the binary, so identical source builds identically and the
    package does not name the Linux user. The project's own compiler flags are kept."""
    options = []
    configured = config.get("build", {}).get("options", [])
    for variable in ("CMAKE_C_FLAGS", "CMAKE_CXX_FLAGS"):
        flags = f'-ffile-prefix-map="{project}"=.'
        for option in configured:
            name, _, value = str(option).removeprefix("-D").partition("=")
            if name.split(":")[0] == variable:
                flags = f"{value} {flags}"
        options.append(f"{variable}={flags}")
    return options


def contains(path: Path, needle: bytes) -> bool:
    try:
        return path.stat().st_size <= 256 * 1024 ** 2 and needle in path.read_bytes()
    except OSError:
        return False


def _version(command: list[str]) -> str:
    try:
        output = subprocess.run(command, capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return output.splitlines()[0].strip() if output.strip() else "unknown"


def _write(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


class _ProgressLog:
    """The porter's log file, flushed line by line and watched for CMake's percentages."""

    def __init__(self, log, out: Path, building: bool):
        self.log, self.out, self.last = log, out, ""
        self.report("Building…" if building else "Configuring the project…")

    def report(self, text: str) -> None:
        if text != self.last:
            try:
                _write(self.out / "progress.txt", text)
            except OSError:
                return  # the app may be reading it; the next line will try again
            self.last = text

    def write(self, line: str) -> None:
        self.log.write(line)
        found = re.match(r"\[ *(\d+)%\]", line)
        if found:
            self.report(f"Building… {found.group(1)}%")

    def flush(self) -> None:
        self.log.flush()


def watch_porter_progress(out: Path) -> None:
    original = porter_build.run_logged

    def logged(command, cwd, log, *args, **kwargs):
        return original(command, cwd, _ProgressLog(log, out, "--build" in command), *args, **kwargs)

    porter_build.run_logged = logged


def run(source: Path, out: Path, overlay: Path | None = None, may_draft: bool = False,
        draft_folder: str = port_draft.DRAFT_DIR, identity: str | None = None,
        canceled: threading.Event | None = None) -> dict:
    outcome = {"ok": False, "stage": "setup", "errors": [], "notes": [], "warning_count": 0, "seconds": 0.0,
               "source": None, "tools": {"porter": PORTER_REVISION}, "package": None,
               "overlay": None, "draft": None, "draft_folder": draft_folder, "build_folder": ".",
               "ignored_makefiles": []}

    def fail(message):
        outcome["errors"] = [{"file": None, "line": None, "message": message}]
        return outcome

    sdk = find_sdk()
    if not sdk:
        return fail("VitaSDK was not found in this Linux environment. Set VITASDK or install it in ~/vitasdk.")
    if not shutil.which("cmake"):
        return fail("CMake was not found in this Linux environment.")
    os.environ["VITASDK"] = str(sdk)
    os.environ["PATH"] = f"{sdk / 'bin'}{os.pathsep}{os.environ['PATH']}"
    outcome["tools"].update(vitasdk=str(sdk), gcc=_version(["arm-vita-eabi-gcc", "--version"]),
                            cmake=_version(["cmake", "--version"]))

    cache = Path.home() / ".cache" / "vitaforge" / "build"
    cache.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="job-", dir=cache))
    project = scratch / "source"
    _write(out / "progress.txt", "Copying the source…")
    try:
        outcome["source"] = copy_source(source, project, canceled)
        if overlay:  # the project's own vita-port/ files win over the source's
            outcome["overlay"] = copy_source(overlay, project, canceled)
        folders, makefiles = port_draft.find_vita_builds(project)
        if may_draft and not folders:
            _write(out / "progress.txt", "Writing a draft Vita build…")
            draft = port_draft.draft(project, name=source.name, folder=draft_folder,
                                     identity=identity or port_draft.draft_identity(source))
            (project / "CMakeLists.txt").unlink(missing_ok=True)
            (project / "CMakeLists.txt").write_text(draft["cmake"], encoding="utf-8")
            _write(out / "draft-CMakeLists.txt", draft["cmake"])
            for name, text in draft["files"].items():
                (out / "draft-files" / name).parent.mkdir(parents=True, exist_ok=True)
                _write(out / "draft-files" / name, text)
                if name == port_draft.ADDED_SETTINGS and overlay and (overlay / name).is_file():
                    continue  # the project's own settings are already in place
                (project / name).parent.mkdir(parents=True, exist_ok=True)
                (project / name).unlink(missing_ok=True)
                (project / name).write_text(text, encoding="utf-8")
            outcome["draft"] = {key: draft[key] for key in ("title_id", "name", "sources", "notes")}
            outcome["ignored_makefiles"] = makefiles[:5]
        elif overlay and (overlay / "CMakeLists.txt").is_file():  # a saved draft is built as it is
            saved = (overlay / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace")
            outcome["shared_paths"] = port_draft.shared_paths(saved)[:10]
        if len(folders) > 1:
            return fail(f"This source has Vita builds in several folders ({', '.join(folders[:5])}) and VitaForge "
                        f"will not guess which is the game's. Put a vita.toml holding [project] source_dir = "
                        f'"{folders[0]}" (or another of them) in this project\'s {draft_folder} folder.')
        outcome["build_folder"] = folders[0] if folders else "."
        root = project / outcome["build_folder"]
        config = porter_build.load_config(root)
        folder = (config.get("project", {}).get("source_dir") or ".").strip("/") or "."
        if not (root / folder / "CMakeLists.txt").is_file():
            where = (root / folder / "CMakeLists.txt").relative_to(project).as_posix()
            return fail(f"There is no {where}, so there is no Vita build to run.")
        watch_porter_progress(out)
        if canceled is not None and canceled.is_set():
            raise Canceled
        result = porter_build.build(root, "native", extra=prefix_map_options(config, project))
        log = root / result["log"]
        clean = lambda text: text.replace(f"{project}/", "").replace(str(project), ".")
        outcome.update(
            ok=result["ok"], stage=result["stage"], seconds=result["seconds"], warning_count=result["warning_count"],
            notes=[clean(note) for note in result["notes"]],
            errors=[{**error, "file": clean(error["file"]) if error.get("file") else None,
                     "message": clean(error["message"])} for error in result["errors"]],
        )
        if result.get("unresolved"):
            outcome["errors"] += [{"file": None, "line": None, "message": f"Unresolved import: {name}"}
                                  for name in result["unresolved"][:20]]
        if log.is_file():
            _write(out / "vita-build.log", clean(log.read_text(encoding="utf-8", errors="replace")[-4_000_000:]))
        if result["ok"]:
            if result.get("elf") and contains(root / result["elf"], str(scratch).encode()):
                outcome["notes"].append(
                    "The program contains the temporary build folder's path, so rebuilding gives different bytes "
                    "and the package names your Linux user folder. The project's CMake replaces the compiler flags.")
            package = (root / result["vpk"]).resolve()
            if not package.is_relative_to(scratch.resolve()) or not package.is_file():
                return fail("The build reported a package outside its build folder.")
            shutil.copyfile(package, out / "package.vpk")
            digest = hashlib.sha256((out / "package.vpk").read_bytes()).hexdigest()
            outcome["package"] = {"name": package.stem, "sha256": digest, "bytes": package.stat().st_size}
        return outcome
    except Canceled:
        return fail("Build canceled.")
    except SystemExit:  # the porter rejected the project's settings before building
        return fail("The build tool stopped before building. Check the project's vita.toml.")
    except (OSError, ValueError) as exc:
        return fail(str(exc) or "The build could not be run.")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def main(args: list[str]) -> int:
    request = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    out = Path(request["out"])
    finished = threading.Event()
    canceled = _cancel_when_input_closes(finished)
    # The porter prints to stdout and stderr; only the files in the output folder are read.
    try:
        overlay = request.get("overlay")
        payload = {"result": run(Path(request["source"]), out, Path(overlay) if overlay else None,
                                 bool(request.get("draft")), request.get("draft_folder") or port_draft.DRAFT_DIR,
                                 request.get("draft_identity"), canceled)}
    except Exception as exc:
        payload = {"error": describe_error(exc)[:2000]}
    finished.set()  # run() has removed its folder
    if canceled.is_set():
        time.sleep(STOP_LIMIT_SECONDS)  # the watcher ends the process
    _write(out / "outcome.json", json.dumps(payload, ensure_ascii=False))
    sys.stdout.flush()
    # The input watcher is blocked in a read, so leave without interpreter shutdown.
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1:])
