"""Run an attached VPK in Vita3K and describe what happened.

This is the only part of VitaForge that executes an imported artifact. It runs on an explicit,
confirmed request and never as part of inspection. Everything here is portable; the Windows
window handling and process start are in vitaforge/emu.
"""
from __future__ import annotations

import hashlib
import lzma
import re
import struct
import sys
import time
import uuid
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent.parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

from vita_porter import images, sfo  # noqa: E402

from .limits import DEFAULT_LIMITS  # noqa: E402
from .projects import ProjectError, utc_now  # noqa: E402

# Step name -> the Vita3K config.yml binding it presses.
BUTTONS = {
    "cross": "keyboard-button-cross", "circle": "keyboard-button-circle",
    "square": "keyboard-button-square", "triangle": "keyboard-button-triangle",
    "up": "keyboard-button-up", "down": "keyboard-button-down",
    "left": "keyboard-button-left", "right": "keyboard-button-right",
    "start": "keyboard-button-start", "select": "keyboard-button-select",
    "l": "keyboard-button-l1", "r": "keyboard-button-r1",
    "stick-up": "keyboard-leftstick-up", "stick-down": "keyboard-leftstick-down",
    "stick-left": "keyboard-leftstick-left", "stick-right": "keyboard-leftstick-right",
}
DEFAULT_STEPS = """# One step per line: wait SECONDS, shot, press BUTTON, hold BUTTON SECONDS
wait 10
shot
press cross
wait 4
shot
press down
wait 2
shot
wait 15
shot
"""
MAX_STEPS = 100
MAX_SHOTS = 20
MAX_STEP_SECONDS = 120
MAX_TOTAL_SECONDS = 600
PRESS_SECONDS = 0.15
START_TIMEOUT_SECONDS = 180  # for the game window, counted from the end of the install
# Vita3K deletes the old copy before unpacking the new one, so an install is only given up when it stops moving.
INSTALL_STALL_SECONDS = 300
# Rewritten beside the worker's output while it waits on an install, so that the app's limits do not cut it off.
INSTALL_FILE = "installing"
# The app asks a running test to stop by creating this file beside the worker's output.
STOP_FILE = "stop"
# While an install is waited on, that file also holds the number of the question being asked (0: none). The app
# writes the user's choice for it, "<number> close" or "<number> wait", to this file.
ANSWER_FILE = "answer"
# A failed install is given this long to tidy up after Vita3K has logged the failure.
FAILED_SECONDS = 10
# The longest that one look at a running test counts for. A longer gap means the PC was asleep or VitaForge was
# suspended: nothing could be seen to move then, so that time is not held against an install.
MAX_TICK_SECONDS = 5
# Vita3K ignores a close request while it is starting a game, so after an install it gets this long to do so.
BOOT_SECONDS = 30
FINISHING = "Finishing the install, then closing"
FIXED_PATHS = "A game with a fixed save path in its own code can still reach real saves."

VERDICTS = {"stayed-up": "Stayed up", "stopped": "Stopped", "not-started": "Did not start"}
# Vita3K halts the game on either of these.
CRASH_LINE = re.compile(r"ending the app|Invalid [^\n]* at 0x[0-9a-fA-F]+ by thread \d+")
_UNIMPLEMENTED = re.compile(r"Unimplemented instruction")
# A fragment runs until the next timestamped log line, and may contain line breaks of its own.
_TTY = re.compile(r"\*\*\* TTY: (.*?)(?=\n\[\d\d:\d\d:\d\d\.\d{3}\] \||\Z)", re.S)


def parse_steps(text: str) -> list[tuple]:
    steps: list[tuple] = []
    total, shots = 0.0, 0
    for number, line in enumerate(text.splitlines(), 1):
        for part in line.split("#", 1)[0].split(";"):
            words = part.lower().split()
            if not words:
                continue
            action, rest = words[0], words[1:]
            try:
                if action == "shot" and not rest:
                    step, seconds = ("shot",), 0.0
                    shots += 1
                elif action == "wait" and len(rest) == 1:
                    seconds = _seconds(rest[0])
                    step = ("wait", seconds)
                elif action == "press" and len(rest) == 1:
                    seconds = PRESS_SECONDS
                    step = ("press", _button(rest[0]), seconds)
                elif action == "hold" and len(rest) == 2:
                    seconds = _seconds(rest[1])
                    step = ("press", _button(rest[0]), seconds)
                else:
                    raise ValueError("expected wait SECONDS, shot, press BUTTON or hold BUTTON SECONDS")
            except ValueError as exc:
                raise ProjectError(f"Step on line {number}: {exc}.") from exc
            steps.append(step)
            total += seconds
    if not steps:
        raise ProjectError("Add at least one step.")
    if len(steps) > MAX_STEPS or shots > MAX_SHOTS:
        raise ProjectError(f"Use at most {MAX_STEPS} steps and {MAX_SHOTS} screenshots.")
    if total > MAX_TOTAL_SECONDS:
        raise ProjectError(f"The steps take longer than {MAX_TOTAL_SECONDS // 60} minutes.")
    return steps


def _seconds(word: str) -> float:
    try:
        value = float(word)
    except ValueError:
        raise ValueError(f"'{word}' is not a number of seconds") from None
    if not 0 < value <= MAX_STEP_SECONDS:
        raise ValueError(f"seconds must be above 0 and at most {MAX_STEP_SECONDS}")
    return value


def _button(word: str) -> str:
    if word not in BUTTONS:
        raise ValueError(f"unknown button '{word}' (use {', '.join(BUTTONS)})")
    return word


def step_seconds(steps: list[tuple]) -> float:
    return sum(step[-1] for step in steps if step[0] != "shot")


def describe_step(step: tuple) -> str:
    if step[0] == "shot":
        return "shot"
    if step[0] == "wait":
        return f"wait {step[1]:g}"
    return f"press {step[1]}" if step[2] == PRESS_SECONDS else f"hold {step[1]} {step[2]:g}"


def game_output(log: str) -> list[str]:
    """What the game itself printed.

    Vita3K logs each write as a separate `*** TTY:` entry and a newline as an empty one. On Windows its
    lines end in CR CR LF.
    """
    fragments = _TTY.findall(re.sub(r"\r+\n", "\n", log))
    lines = "".join(fragment or "\n" for fragment in fragments).splitlines()
    return [line.strip()[:240] for line in lines if line.strip()]


def fault_summary(line: str) -> str:
    """The readable part of a Vita3K fault line; the whole line stays in the report details."""
    return line.rsplit("]: ", 1)[-1].split(". Set LOG_", 1)[0]


def package_identity(path: Path) -> dict:
    """Read the title ID and hashes from a VPK without extracting or running it."""
    try:
        if path.stat().st_size > DEFAULT_LIMITS.max_archive_bytes:
            raise ProjectError("The VPK is too large to test.")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
        with zipfile.ZipFile(path) as archive:
            members = {}
            for name, limit in (("sce_sys/param.sfo", DEFAULT_LIMITS.max_archive_metadata_bytes),
                                ("eboot.bin", DEFAULT_LIMITS.max_archive_eboot_bytes)):
                if archive.getinfo(name).file_size > limit:
                    raise ProjectError(f"{name} is too large to test.")
                members[name] = archive.read(name)
    except ProjectError:
        raise
    except KeyError as exc:
        raise ProjectError("The VPK has no sce_sys/param.sfo and eboot.bin. Inspect it first.") from exc
    except (OSError, zipfile.BadZipFile, ValueError, RuntimeError, NotImplementedError, EOFError, zlib.error,
            lzma.LZMAError) as exc:
        raise ProjectError(f"Could not read the VPK: {exc}") from exc
    try:
        values = sfo.parse(members["sce_sys/param.sfo"])
    except (ValueError, struct.error) as exc:
        raise ProjectError("This VPK is damaged: its param.sfo file, which names the game, is cut short or not "
                           "valid. Build the package again, or get a fresh copy of it.") from exc
    title_id = str(values.get("TITLE_ID", ""))
    if not re.fullmatch(r"[A-Z]{4}\d{5}", title_id):
        raise ProjectError("The VPK has no valid title ID.")
    return {
        "title_id": title_id,
        "title": str(values.get("TITLE", ""))[:128],
        "sha256": digest.hexdigest(),
        "eboot_sha256": hashlib.sha256(members["eboot.bin"]).hexdigest(),
    }


def install_notice(title_id: str, found: bool | None, name: str = "") -> str | None:
    """What to say before testing about a copy of this title already in Vita3K (found None: unknown)."""
    if found is None:
        return f"VitaForge could not check whether {title_id} is already installed in Vita3K."
    if not found:
        return None
    called = f" ({name})" if name else ""
    return f"A game with title ID {title_id}{called} is already installed. This test replaces it."


def is_blank(rgb: bytes) -> bool:
    """True when nearly every sampled pixel is one colour."""
    counts: dict[tuple, int] = {}
    for offset in range(0, len(rgb) - 2, 3 * 97):
        colour = (rgb[offset] >> 3, rgb[offset + 1] >> 3, rgb[offset + 2] >> 3)
        counts[colour] = counts.get(colour, 0) + 1
    return not counts or max(counts.values()) >= 0.995 * sum(counts.values())


def awake_clock(clock=time.monotonic):
    """A clock that leaves out time nobody was watching. It has to be read at least every MAX_TICK_SECONDS."""
    last, total = clock(), 0.0

    def now() -> float:
        nonlocal last, total
        latest = clock()
        total += min(latest - last, MAX_TICK_SECONDS)
        last = latest
        return total

    return now


def run_steps(session, steps: list[tuple], save_shot, progress=lambda text: None,
              sleep=time.sleep, clock=time.monotonic, stopping=lambda: False, installing=lambda question=0: None,
              answer=lambda question: None) -> dict:
    """Drive one already started emulator session. `session` is a Vita3KSession or a test double."""
    seen = {"started": False, "steps_done": 0, "steps_total": len(steps), "stopped_during": None,
            "shots": [], "not_responding": False, "seconds": 0.0, "canceled": False, "stalled": False,
            "install_failed": None, "gave_up": False}
    progress("Installing in Vita3K…")
    clock = awake_clock(clock)
    finishing, installed_at = False, None
    activity, moved_at = None, clock()  # any sign of life from Vita3K
    done, done_at = None, clock()  # the install itself getting somewhere
    questions, asking = 0, False
    while not (ready := session.game_ready()):
        if installed_at is None and session.install_finished():
            installed_at = clock()
            if not finishing:
                progress("Waiting for the game window…")
        if stopping():
            if not finishing:
                progress(FINISHING)
                finishing = True
            if installed_at is not None and clock() - installed_at >= BOOT_SECONDS:
                break
        if not session.running():
            break
        if installed_at is None:
            latest = session.install_activity()
            if latest != activity:
                activity, moved_at = latest, clock()
            reached = session.install_progress()
            if reached != done:
                done, done_at, asking = reached, clock(), False
            failure = session.install_failure()
            if failure and clock() - done_at >= FAILED_SECONDS:
                seen["install_failed"] = failure
                break
            if clock() - moved_at >= INSTALL_STALL_SECONDS:
                seen["stalled"] = True
                break
            if asking:
                reply = answer(questions)
                if reply == "close":
                    seen["gave_up"] = True
                    break
                if reply == "wait":
                    done_at, asking = clock(), False
            elif clock() - done_at >= INSTALL_STALL_SECONDS:
                # Still busy, but not visibly with the install: it may have failed, so the user chooses.
                questions, asking = questions + 1, True
            installing(questions if asking else 0)
        elif asking:
            asking = False
            installing(0)
        elif clock() - installed_at >= START_TIMEOUT_SECONDS:
            break
        session.close_prompts()
        sleep(0.5)
    if asking:
        installing(0)
    if not ready:
        seen["canceled"] = stopping()
        return seen
    seen["started"] = True
    began = clock()
    previous, pressed_since_shot = None, False

    def alive():
        return session.running() and session.game_ready()

    for index, step in enumerate(steps, 1):
        if stopping():
            break
        progress(f"Step {index} of {len(steps)}: {describe_step(step)}")
        session.close_prompts()
        if not alive():
            seen["stopped_during"] = f"before step {index} ({describe_step(step)})"
            break
        if step[0] == "wait":
            until = clock() + step[1]
            while alive() and not stopping() and clock() < until:
                sleep(min(0.5, max(0.01, until - clock())))
        elif step[0] == "press":
            session.press(step[1], step[2])
            pressed_since_shot = True
        else:
            try:
                width, height, rgb = session.capture()
            except ProjectError:
                sleep(1)
                if alive():
                    raise
                seen["stopped_during"] = f"during step {index} ({describe_step(step)})"
                break
            name = f"shot-{len(seen['shots']) + 1:02d}.png"
            save_shot(name, width, height, rgb)
            seen["shots"].append({
                "name": name, "at": round(clock() - began, 1), "blank": is_blank(rgb),
                "unchanged_after_input": pressed_since_shot and rgb == previous,
            })
            previous, pressed_since_shot = rgb, False
        if not alive():
            seen["stopped_during"] = f"during step {index} ({describe_step(step)})"
            break
        if stopping():
            break
        seen["steps_done"] = index
        seen["not_responding"] = seen["not_responding"] or session.hung()
    seen["canceled"] = stopping()
    seen["seconds"] = round(clock() - began, 1)
    return seen


def build_result(artifact: dict, package: dict, steps: list[tuple], seen: dict, log: str,
                 environment: dict) -> dict:
    """Turn observations into a snapshot in the same shape as an inspection result."""
    crash_lines = [line.strip()[:240] for line in log.splitlines() if CRASH_LINE.search(line)]
    findings, blockers = [], []

    def finding(severity, category, message):
        findings.append({"severity": severity, "category": category, "message": message})
        if severity == "blocker":
            blockers.append(message)

    mismatch = environment.get("installed_eboot_sha256") not in (None, package["eboot_sha256"])
    if mismatch:
        verdict = "not-started"
        finding("blocker", "Wrong package ran",
                "The copy installed in Vita3K does not match this VPK, so this run does not test it.")
    elif seen.get("install_failed"):
        verdict = "not-started"
        reason = fault_summary(seen["install_failed"]).rstrip(".")
        finding("blocker", "Install failed",
                f"Vita3K could not install the package: {reason}. Any copy of this title that was installed before "
                "may be gone.")
    elif seen.get("gave_up"):
        verdict = "not-started"
        finding("blocker", "Install not finished",
                "Vita3K was closed at your request while VitaForge could not tell whether it was still installing, "
                "so the installed copy may be incomplete.")
    elif seen.get("stalled"):
        verdict = "not-started"
        finding("blocker", "Install stalled",
                f"The install made no progress for {INSTALL_STALL_SECONDS // 60} minutes, so Vita3K was closed. "
                "Either it failed (see vita3k.log) or it stopped part way, leaving the installed copy incomplete.")
    elif not seen["started"]:
        verdict = "not-started"
        finding("blocker", "Game did not start",
                "No game window appeared. Vita3K may have failed to install the package, or be showing a dialog.")
    elif crash_lines:
        verdict = "stopped"
        finding("blocker", "Game crashed", f"Vita3K logged a fatal fault: {fault_summary(crash_lines[0])}")
    elif seen["stopped_during"]:
        verdict = "stopped"
        finding("blocker", "Game stopped", f"The game window or Vita3K closed {seen['stopped_during']}.")
    else:
        verdict = "stayed-up"
        finding("pass", "Stayed up",
                f"The game window was still open after all {seen['steps_total']} steps "
                f"({seen['seconds']:g} seconds) in Vita3K. Check the screenshots: this does not show that "
                "the game looks or plays correctly.")

    if seen["started"] and environment.get("installed_eboot_sha256") is None:
        finding("warning", "Build not confirmed",
                "VitaForge could not confirm which build ran: the installed eboot.bin could not be read.")

    shots = seen["shots"]
    if shots and all(shot["blank"] for shot in shots):
        finding("warning", "Blank screen", "Every screenshot was a single colour.")
    if any(shot["unchanged_after_input"] for shot in shots):
        finding("warning", "No visible reaction",
                "At least one screenshot was identical to the one before although a button was pressed in between. This "
                "can be normal: some screens only react to touch, which this test does not try, or to other buttons. "
                "To check, start the game in Vita3K and click in its window, which counts as touch.")
    if seen["not_responding"]:
        finding("warning", "Not responding", "Windows reported the emulator window as not responding.")
    unimplemented = len(_UNIMPLEMENTED.findall(log))
    if unimplemented:
        finding("warning", "Emulator limits", f"Vita3K logged {unimplemented} unimplemented instruction(s).")

    printed = game_output(log)
    errors = list(dict.fromkeys(line for line in printed
                                if re.search(r"(?i)\b(error|critical|fatal)\b|fail|could not|cannot|not found", line)))
    if errors:
        missing = any(re.search(r"(?i)no such file|(?=.*[\w-]\.[a-z]\w{1,4}\b).*(?:not found|(?:could not|couldn't|cannot|can't) "
                                r"(?:find|open|load))", line) for line in errors)
        finding("warning" if verdict == "stayed-up" else "info", "The game reported errors",
                " | ".join(errors[-4:]) + (f" | and {len(errors) - 4} earlier" if len(errors) > 4 else "")
                + ("\nA file that was not found can be harmless: games often look for optional files, or for saves that "
                   "do not exist yet." if missing else ""))

    details = [
        f"Emulator:     {environment.get('emulator', '')}",
        f"Version:      {environment.get('version') or 'not found in the log'}",
        f"Title:        {package['title']} ({package['title_id']})",
        f"VPK SHA-256:  {package['sha256']}",
        f"Steps done:   {seen['steps_done']} of {seen['steps_total']}",
        "",
        "Steps:",
        *[f"  {describe_step(step)}" for step in steps],
        "",
        "Screenshots (saved beside this report):",
        *([f"  {shot['name']} at {shot['at']:g}s" for shot in shots] or ["  none"]),
    ]
    if printed:
        details += ["", f"What the game printed (last {min(40, len(printed))} of {len(printed)} lines):",
                    *[f"  {line}" for line in printed[-40:]]]
    if crash_lines:
        details += ["", "Fault lines from vita3k.log:", *[f"  {line}" for line in crash_lines[:10]]]
    now = datetime.now(timezone.utc)
    return {
        "schema": 1,
        "id": f"{now.strftime('%Y%m%dT%H%M%SZ')}-vpk-{uuid.uuid4().hex[:8]}",
        "kind": "vpk",
        "title": "Emulator test",
        "created_at": utc_now(),
        "artifact": artifact,
        "artifact_after": artifact,
        "status": "complete",
        "error": None,
        "summary": f"{VERDICTS[verdict]} in Vita3K · {seen['steps_done']}/{seen['steps_total']} steps · "
                   f"{len(shots)} screenshot(s)",
        "blockers": blockers,
        "findings": findings,
        "capabilities": [
            {"level": "experimental", "name": "Vita3K emulator test",
             "detail": "Installs and starts the package, presses the listed buttons and watches the window and log. "
                       "It cannot judge whether the game looks, sounds or plays correctly."},
            {"level": "unknown", "name": "Physical Vita",
             "detail": "Not tested. An emulator result does not establish hardware behaviour."},
        ],
        "details_text": "\n".join(details),
        "limitations": [
            "Buttons are pressed on a timer without looking at the screen.",
            "Touch input, audio and save data are not checked.",
        ],
        "data": {
            "type": "emulator-test", "verdict": verdict, "package": package,
            "environment": environment, "observations": seen,
        },
    }
