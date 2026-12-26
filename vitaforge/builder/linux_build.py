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
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP_ROOT / "vendor"), str(APP_ROOT.parent)]

from vita_porter import build as porter_build  # noqa: E402
from vita_porter import scan  # noqa: E402

from vitaforge.builder import confine  # noqa: E402
from vitaforge.core import home_art, port_draft  # noqa: E402
from vitaforge.core.projects import describe_error  # noqa: E402

PORTER_REVISION = "a407847"
MAX_FILES = 50_000
MAX_BYTES = 2 * 1024 ** 3
SKIP_DIRS = {".git", ".vitaforge"}
STOP_LIMIT_SECONDS = 60
NO_LIMITS = ("A build with an AI's changes is only run where Linux can keep it away from your own files, and this one can't. "
             "On Windows, close VitaForge, run wsl --update and then wsl --shutdown in a terminal, and try again.")


class NoLimits(Exception):
    """This Linux can't keep a build away from the user's files."""


class Refused(Exception):
    """A build left a link to a file that it may not open."""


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

    def __init__(self, log, tell, building: bool):
        self.log, self.tell, self.last = log, tell, ""
        self.report("Building…" if building else "Configuring the project…")

    def report(self, text: str) -> None:
        if text != self.last:
            try:
                self.tell(text)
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


def watch_porter_progress(tell) -> None:
    original = porter_build.run_logged

    def logged(command, cwd, log, *args, **kwargs):
        return original(command, cwd, _ProgressLog(log, tell, "--build" in command), *args, **kwargs)

    porter_build.run_logged = logged


def files_outside(log: str, scratch: Path, sdk: Path) -> list[str]:
    """Files that are not the game's, VitaSDK's or the system's, but that a build's messages are about: it was refused
    them, or says that something is wrong in them."""
    inside = [Path(os.path.realpath(path)) for path in (scratch, sdk, *confine.SYSTEM, *confine.DEVICES)] + [scratch, sdk]
    found = []
    for line in log.splitlines():
        # The last is what the assembler says for either reason.
        denied = any(words in line for words in ("Permission denied", "Operation not permitted", "Error: file not found"))
        for name in re.findall(r"(?<![\w.\-/])/[^\s:'\"`,()\u2018\u2019]+" if denied else
                               r"^(?:In file included from |\s+from )?(/[^:]+):\d+", line):
            path = Path(os.path.normpath(name))
            if denied and path.parent == Path("/tmp"):
                continue  # a script that wants a place for a temporary file, and is told so by the error
            if not any(path.is_relative_to(folder) for folder in inside) and str(path) not in found:
                found.append(str(path))
    return found[:5]


def program_bytes(elf: Path) -> int:
    """How much memory a 32-bit program takes when it is loaded, from its header."""
    with elf.open("rb") as handle:
        header = handle.read(52)
        if header[:5] != b"\x7fELF\x01":
            return 0
        start, size, count = (*struct.unpack_from("<I", header, 28), *struct.unpack_from("<HH", header, 42))
        handle.seek(start)
        table = handle.read(size * count)
    return sum(struct.unpack_from("<I", table, size * index + 20)[0] for index in range(count)
               if struct.unpack_from("<I", table, size * index)[0] == 1)


def memory_limit(project: Path, elf: Path) -> tuple[int, int] | None:
    """(MB the game can have, MB its program takes) when a drafted game's memory does not fit beside the program."""
    cmake = (project / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace")
    if "VFD_HEAP_LIMIT" not in cmake:
        return None
    program = -(-program_bytes(elf) // 1024 ** 2)
    room = port_draft.APP_MB - port_draft.MEMORY_SPARE_MB - program
    settings = project / port_draft.ADDED_SETTINGS
    text = settings.read_text(encoding="utf-8", errors="replace") if settings.is_file() else ""
    asked = re.findall(r"(?im)^\W*memory[ \t]*=[ \t]*(\d+)", text)
    if int(asked[-1] if asked else port_draft.MEMORY_MB) <= room or room < port_draft.MEMORY_LOW_MB:
        return None
    return room, program


def add_home_screen(project: Path, name: str, draft_folder: str) -> list[str]:
    """Pictures for a drafted build. In this copy, a draft from before there were any is made to package them too."""
    build_file = project / "CMakeLists.txt"
    cmake = build_file.read_text(encoding="utf-8", errors="replace")
    if (changed := port_draft.with_pictures(cmake)) != cmake:
        cmake = changed
        build_file.write_text(cmake, encoding="utf-8")
    if f"/{home_art.ART_DIR}/${{picture}}" not in cmake:
        return []
    named = re.search(r'(?m)^vita_create_vpk\(.* NAME "([^"\\$]+)"', cmake)
    try:
        return home_art.add(project, scan.walk(project, set(), MAX_FILES), named.group(1) if named else name, draft_folder)
    except (OSError, ValueError, scan.ScanLimitError) as exc:  # the game is worth building without them
        shutil.rmtree(project / home_art.ART_DIR, ignore_errors=True)
        return [f"No home screen pictures were made: {exc}"]


def _asked_for(files) -> str:
    return (f"The build with the AI's changes asked for a file outside the game: {', '.join(files)}. VitaForge did not let it "
            "read that.")


def build_copy(job: dict, tell, package) -> dict:
    """Build the copy in the scratch folder and read what came of it. The package goes to the open file `package`.

    A build can leave links behind, so with an AI's changes this whole function runs inside the limits: a file that the
    build may not open can't be opened for it here either."""
    scratch, root = Path(job["scratch"]), Path(job["root"])
    project, sdk = scratch / "source", Path(os.environ["VITASDK"])
    watch_porter_progress(tell)
    result = porter_build.build(root, "native", extra=job["options"])
    fitted = memory_limit(project, root / result["elf"]) if result["ok"] and result.get("elf") else None
    if fitted:
        result = porter_build.build(root, "native", extra=[*job["options"], f"VFD_HEAP_LIMIT={fitted[0]}"])
    clean = lambda text: text.replace(f"{project}/", "").replace(str(project), ".").replace(f"{scratch}/", "")
    done = {"ok": result["ok"], "stage": result["stage"], "seconds": result["seconds"], "warning_count": result["warning_count"],
            "notes": [clean(note) for note in result["notes"]], "log": "",
            "errors": [{**error, "file": clean(error["file"]) if error.get("file") else None,
                        "message": clean(error["message"])} for error in result["errors"]]}
    if fitted:
        done["notes"].append(
            f"The program itself takes {fitted[1]} MB, so the game gets {fitted[0]} MB of memory: more would not fit "
            f"in the {port_draft.APP_MB} MB a Vita app has.")
    done["errors"] += [{"file": None, "line": None, "message": f"Unresolved import: {name}"}
                       for name in (result.get("unresolved") or [])[:20]]
    log = root / result["log"]
    if log.is_file():
        text = log.read_text(encoding="utf-8", errors="replace")
        done["log"], done["outside"] = clean(text[-4_000_000:]), files_outside(text, scratch, sdk)
    if result["ok"]:
        if result.get("elf") and contains(root / result["elf"], str(scratch).encode()):
            done["notes"].append(
                "The program contains the temporary build folder's path, so rebuilding gives different bytes "
                "and the package names your Linux user folder. The project's CMake replaces the compiler flags.")
        built = (root / result["vpk"]).resolve()
        if not built.is_relative_to(scratch.resolve()) or not built.is_file():
            raise ValueError("The build reported a package outside its build folder.")
        with built.open("rb") as stream:
            shutil.copyfileobj(stream, package)
        package.flush()
        done["package"] = built.stem
    return done


def _may_read(sdk: Path) -> list[str]:
    """What a build with an AI's changes may read besides its own copy and the system's tools."""
    home = Path.home().resolve()
    if home.is_relative_to(sdk.resolve()):
        raise ValueError(f"VitaSDK is in {sdk}, which also holds your own files. Move it to a folder of its own first.")
    read = [sdk.resolve(), APP_ROOT]
    read += [folder for folder in (Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve())
             if not home.is_relative_to(folder)]
    for name in ("cmake", "make", "ninja", "pkg-config"):  # not always from the system's own folders
        if found := shutil.which(name):
            for tool in {Path(found), Path(found).resolve()}:
                read.append(tool)
                if tool.parent.name == "bin":
                    read += [tool.parent.parent / "lib", *(tool.parent.parent / "share").glob("cmake*")]
    return [str(path) for path in read]


def build_within_limits(job: dict, sdk: Path, tell, package) -> dict:
    """build_copy() in a process of its own that can open only the scratch folder, VitaSDK and the system's tools. The
    files it writes for the user are opened here, and what it says comes back through a pipe."""
    read, home = _may_read(sdk), Path(job["scratch"], "home")
    home.mkdir()
    child = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--within-limits", str(package.fileno())],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                             encoding="utf-8", errors="replace", pass_fds=(package.fileno(),),
                             env=confine.clean_environment(str(home)), cwd=home)
    said = {}
    with child:
        child.stdin.write(json.dumps({**job, "read": read}))
        child.stdin.close()
        for line in child.stdout:
            try:
                said = json.loads(line)
            except ValueError:
                continue
            if "progress" in said:
                try:
                    tell(str(said["progress"])[:200])
                except OSError:
                    pass  # the app may be reading it; the next line will try again
    if child.returncode:  # killed, so the last thing said need not be its own
        raise ValueError("The build was stopped before it ended.")
    if said.get("no_limits"):
        raise NoLimits
    if said.get("refused"):
        raise Refused(str(said["refused"])[:300])
    if "error" in said or "ok" not in said:
        raise ValueError(str(said.get("error") or "The build ended without a result.")[:2000])
    return said


def _within_limits(package: int) -> None:
    """What build_within_limits() starts. Everything is imported by now; from restrict() on nothing else can be read."""
    job = json.loads(sys.stdin.read())
    answers = os.fdopen(os.dup(1), "w", encoding="utf-8")
    silent = os.open(os.devnull, os.O_RDWR)
    for stream in (0, 1):  # the porter prints, and nothing it starts may answer in its place
        os.dup2(silent, stream)

    def answer(said: dict) -> None:
        answers.write(json.dumps(said) + "\n")
        answers.flush()
    try:
        if not confine.version():
            raise OSError("Landlock is missing")
        confine.restrict(job["read"], [job["scratch"]])
    except OSError:
        return answer({"no_limits": True})
    try:
        with os.fdopen(package, "wb") as stream:
            answer(build_copy(job, lambda text: answer({"progress": text}), stream))
    except SystemExit:
        answer({"error": "The build tool stopped before building. Check the project's vita.toml."})
    except PermissionError as exc:
        answer({"refused": os.path.realpath(exc.filename or "")})
    except Exception as exc:
        answer({"error": str(exc) or "The build could not be run."})


def run(source: Path, out: Path, overlay: Path | None = None, may_draft: bool = False,
        draft_folder: str = port_draft.DRAFT_DIR, identity: str | None = None,
        canceled: threading.Event | None = None, changes: Path | None = None, build_additions: str = "") -> dict:
    outcome = {"ok": False, "stage": "setup", "errors": [], "notes": [], "home_screen": [], "warning_count": 0, "seconds": 0.0,
               "source": None, "tools": {"porter": PORTER_REVISION}, "package": None,
               "overlay": None, "ai_changes": None, "draft": None, "draft_folder": draft_folder, "build_folder": ".",
               "ignored_makefiles": []}

    def fail(message):
        outcome["ok"] = False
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
    by_ai = bool(changes or build_additions)
    scratch = Path(tempfile.mkdtemp(prefix="job-", dir=cache))
    project = scratch / "source"
    _write(out / "progress.txt", "Copying the source…")
    try:
        outcome["source"] = copy_source(source, project, canceled)
        if overlay:  # the project's own vita-port/ files win over the source's
            outcome["overlay"] = copy_source(overlay, project, canceled)
        if changes:  # what the user's AI changed, on top of both
            outcome["ai_changes"] = copy_source(changes, project, canceled)
        folders, makefiles = port_draft.find_vita_builds(project)
        if may_draft and not folders:
            _write(out / "progress.txt", "Writing a draft Vita build…")
            draft = port_draft.draft(project, name=source.name, folder=draft_folder,
                                     identity=identity or port_draft.draft_identity(source), sdk=sdk)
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
        if build_additions:
            build_file = project / "CMakeLists.txt"
            if not build_file.is_file() or not port_draft.is_draft(build_file.read_text(encoding="utf-8", errors="replace")):
                return fail("The build settings an AI added only fit a build file VitaForge wrote. Undo its changes first.")
            with build_file.open("a", encoding="utf-8") as stream:
                stream.write(build_additions)
            outcome["ai_build_settings"] = True
        if outcome["draft"] or outcome.get("shared_paths") is not None:
            outcome["home_screen"] = add_home_screen(project, source.name, draft_folder)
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
        if canceled is not None and canceled.is_set():
            raise Canceled
        job = {"scratch": str(scratch), "root": str(root), "options": prefix_map_options(config, project)}
        tell = lambda text: _write(out / "progress.txt", text)
        with (out / "package.tmp").open("w+b") as package:
            done = build_within_limits(job, sdk, tell, package) if by_ai else build_copy(job, tell, package)
            if done["log"]:
                _write(out / "vita-build.log", done["log"][-4_000_000:])
            for name in ("ok", "stage", "seconds", "warning_count", "notes", "errors"):
                outcome[name] = done[name]
            if by_ai and not outcome["ok"] and done.get("outside"):
                outcome["ai_stopped"] = _asked_for(done["outside"])
            if outcome["ok"]:
                package.seek(0)
                content = package.read()
                outcome["package"] = {"name": done["package"], "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
        if outcome["ok"]:
            os.replace(out / "package.tmp", out / "package.vpk")
        return outcome
    except Canceled:
        return fail("Build canceled.")
    except NoLimits:
        outcome["ai_stopped"] = NO_LIMITS
        return fail(NO_LIMITS)
    except Refused as exc:
        outcome["ai_stopped"] = _asked_for(exc.args)
        return fail(outcome["ai_stopped"])
    except SystemExit:  # the porter rejected the project's settings before building
        return fail("The build tool stopped before building. Check the project's vita.toml.")
    except (OSError, ValueError) as exc:
        return fail(str(exc) or "The build could not be run.")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
        (out / "package.tmp").unlink(missing_ok=True)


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
                                 request.get("draft_identity"), canceled,
                                 Path(request["changes"]) if request.get("changes") else None,
                                 request.get("build_additions") or "")}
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
    if sys.argv[1] == "--within-limits":
        _within_limits(int(sys.argv[2]))
    else:
        main(sys.argv[1:])
