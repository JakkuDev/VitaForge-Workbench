"""Run one emulator test in its own process. It is asked to stop by a file, so that it can finish an install
and close the emulator itself; if it is killed, the emulator goes with it."""

import hashlib
import json
import re
import sys
import threading
from pathlib import Path

from ..core import emulator
from ..core.job_folder import discard, watch_app
from ..core.projects import ProjectError, ProjectStore, atomic_write_text, default_config_dir, describe_error
from ..core.service import artifact_metadata
from .vita3k_win32 import Vita3KSession, find_vita3k, read_config


def _installed_hash(exe: Path, title_id: str) -> str | None:
    """Hash of the eboot.bin Vita3K has installed for this title, to prove which build ran."""
    preference = read_config(exe).get("pref-path")
    if not preference:
        return None
    try:
        data = (Path(preference) / "ux0" / "app" / title_id / "eboot.bin").read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()


def run(project_root: str, steps_file: str, out_dir: Path, session_type=Vita3KSession,
        app_gone=lambda: False) -> dict:
    steps = emulator.parse_steps(Path(steps_file).read_text(encoding="utf-8"))
    store = ProjectStore()
    project = store.open(project_root)
    vpk = store.get_artifact(project, "vpk")
    if not vpk or not vpk.is_file():
        raise ProjectError("Attach a VPK package first.")
    exe = find_vita3k(default_config_dir())
    if not exe:
        raise ProjectError("Vita3K was not found. Choose Vita3K.exe in the test window.")
    package = emulator.package_identity(vpk)
    artifact = artifact_metadata("vpk", vpk)

    def progress(text):
        try:
            atomic_write_text(out_dir / "progress.txt", text)
        except OSError:
            pass  # The reader may hold the file for a moment; progress is only informative.

    def save_shot(name, width, height, rgb):
        emulator.images.write_png(out_dir / name, width, height, rgb, color_type=2, bit_depth=8)

    def stopping():
        return app_gone() or (out_dir / emulator.STOP_FILE).exists()

    if stopping():
        raise ProjectError("Emulator test canceled.")
    beats = 0

    def installing(question=0):
        nonlocal beats
        beats += 1
        try:
            (out_dir / emulator.INSTALL_FILE).write_text(f"{beats} {question}", encoding="utf-8")
        except OSError:
            pass  # The next one is half a second away.

    def answer(question):
        try:
            number, _, reply = (out_dir / emulator.ANSWER_FILE).read_text(encoding="utf-8").partition(" ")
        except (OSError, UnicodeError):
            return None
        return reply if number == str(question) else None

    session = session_type(exe, vpk, package["title_id"])
    session.stopping = stopping
    try:
        seen = emulator.run_steps(session, steps, save_shot, progress, stopping=stopping, installing=installing,
                                  answer=answer)
    finally:
        progress("Closing Vita3K…")
        session.close()
    if seen["canceled"]:
        lost = ""
        if seen["install_failed"]:
            lost = (" Vita3K could not install the package; any copy of this title that was installed before may "
                    "be gone.")
        elif seen["gave_up"]:
            lost = (" Vita3K was closed at your request while the install may not have finished; the installed "
                    "copy may be incomplete.")
        elif seen["stalled"]:
            lost = (" The install had stopped making progress, so Vita3K was closed; the installed copy may be "
                    "incomplete.")
        raise ProjectError("Emulator test canceled." + lost)
    log = session.log_text()
    if log:
        (out_dir / "vita3k.log").write_text(log, encoding="utf-8")
    if emulator.package_identity(vpk)["sha256"] != package["sha256"]:
        raise ProjectError("The VPK changed during the test, so the run was discarded.")
    version = re.search(r"Vita3K v(\S+ \S+)", log)
    environment = {
        "emulator": str(exe),
        "version": version.group(1) if version else None,
        "installed_eboot_sha256": _installed_hash(exe, package["title_id"]) if seen["started"] else None,
    }
    return emulator.build_result(artifact, package, steps, seen, log, environment)


def main(args: list[str]) -> int:
    project_root, steps_file, output = args
    out_dir = Path(output).parent
    # If the app is closed by force, the test ends as if it had been canceled: an install is finished first. If
    # that install then needs a question answered, Vita3K is left for the user to close.
    gone = threading.Event()
    watch_app(gone.set)
    try:
        result = run(project_root, steps_file, out_dir, app_gone=gone.is_set)
        payload = json.dumps({"result": result}, ensure_ascii=False, allow_nan=False)
    except (Exception, SystemExit) as exc:
        payload = json.dumps({"error": describe_error(exc)[:2000]})
    if gone.is_set():
        discard(out_dir)
        return 3
    atomic_write_text(Path(output), payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
