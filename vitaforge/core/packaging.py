"""Turn a build outcome into a saved result. Running the build is in vitaforge/builder."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from .port_draft import NOTE_TOPICS, scan
from .projects import utc_now

VERDICTS = {"built": "Built", "failed": "Build failed"}


def _library(header: str) -> dict | None:
    """What VitaForge knows about the library a header belongs to."""
    name = header.rsplit("/", 1)[-1].lower()
    for library in scan.deps_table()["deps"].values():
        if name == library.get("bare", "").lower() or any(re.search(rx, header) for rx in library.get("includes", [])):
            return library
    return None


def _hint(errors: list[dict], kept: str | None = None) -> str | None:
    """What a missing header means. kept: the project's folder for this source's draft, when a draft was built."""
    for error in errors:
        missing = re.search(r"([\w./+-]+\.(?:h|hpp|hh)): No such file or directory", error.get("message", ""))
        if not missing:
            continue
        header = missing.group(1)
        library = _library(header)
        if library and library["status"] == "available" and library.get("vdpm"):
            return (f"The compiler could not find {header}, which belongs to {library['name']}. VitaSDK offers it as the "
                    f"package {library['vdpm']}. VitaForge does not install anything.")
        if library and library["status"] in scan.PLAIN_STATUS:
            return (f"The compiler could not find {header}. It belongs to {library['name']}, which "
                    f"{scan.PLAIN_STATUS[library['status']]}, so that part of the game needs changing.")
        text = (f"The compiler could not find {header}. It may be a library that is not in your "
                "VitaSDK, or a file missing from this folder. VitaForge does not install anything.")
        if kept and ".." not in header.split("/") and not header.startswith("/"):
            text += (f" Some downloads leave out a library the game needs. If you have it, put its files in this project's "
                     f"{kept} folder so that {kept}/{header} exists, delete {kept}/CMakeLists.txt and build again.")
        return text
    return None


def _draft_notes(notes: list[str], built: bool) -> list[tuple[str, str, str]]:
    """The draft's notes as (severity, heading, text): one entry for each subject, what needs checking first."""
    texts: dict[str, list[str]] = {topic: [] for topic in NOTE_TOPICS}
    for note in notes:
        topic, _, text = note.partition(": ")
        if topic not in NOTE_TOPICS:
            topic, text = "Draft note", note
        texts.setdefault(topic, []).append(text[:1].upper() + text[1:])
    if built:
        del texts["If the build stopped"]
    return [(NOTE_TOPICS.get(topic, "info"), topic, "\n".join(said)) for topic, said in texts.items() if said]


def describe_error(error: dict) -> str:
    place, message = error.get("file") or "", error.get("message", "")
    if error.get("line"):
        place = f"{place}:{error['line']}"
    return f"{place}: {message}" if place else message


def build_result(artifact: dict, outcome: dict, package_path: str | None) -> dict:
    """A snapshot in the same shape as an inspection result."""
    verdict = "built" if outcome["ok"] and package_path else "failed"
    findings, blockers = [], []

    def finding(severity, category, message):
        findings.append({"severity": severity, "category": category, "message": message})
        if severity == "blocker":
            blockers.append(message)

    errors = outcome.get("errors", [])
    draft = outcome.get("draft")
    kept = outcome.get("draft_folder") or "vita-port"
    if draft:
        finding("warning", "Draft Vita build",
                f"The source had no Vita build, so VitaForge wrote one in {kept}/CMakeLists.txt "
                f"({draft['sources']} source files, title ID {draft['title_id']}). The game's code is unchanged: "
                "check the controls, file paths and screen layout.")
        for entry in _draft_notes(draft.get("notes", []), verdict == "built"):
            finding(*entry)
    elif outcome.get("overlay"):  # an earlier draft, possibly edited since
        finding("info", "Draft Vita build", f"Built with the files in this project's {kept} folder.")
    if outcome.get("ai_changes") or outcome.get("ai_build_settings"):
        finding("warning", "AI changes",
                f"Built with an AI's changes ({(outcome.get('ai_changes') or {}).get('files', 0)} changed files), which "
                "nobody has checked. The game's own files are as they were. See AI changes, in Tools, shows them and "
                "can undo them.")
    for note in outcome.get("home_screen", [])[:5]:
        finding("info", "Home screen", note)
    if outcome.get("shared_paths"):
        finding("warning", "Draft can reach other files",
                f"{kept}/CMakeLists.txt names {', '.join(outcome['shared_paths'])}, outside this draft's own folder. "
                "If the game saves there, testing this package can change a real port's files. Edit those lines in "
                "that file, or delete it and build again to have VitaForge write a new one (your edits to it are "
                "then lost).")
    if outcome.get("build_folder", ".") != ".":
        finding("info", "Source's own Vita build", f"Built from the source's {outcome['build_folder']} folder.")
    if outcome.get("ignored_makefiles"):
        finding("warning", "Vita Makefile not used",
                f"The source has a Vita Makefile ({', '.join(outcome['ignored_makefiles'])}) that VitaForge cannot "
                "run. The draft does not use it, so build with that Makefile if the draft falls short.")
    if verdict == "built":
        finding("pass", "Package built", f"VitaSDK produced {package_path}. Test it before relying on it.")
    else:
        for error in errors[:5] or [{"message": f"The build failed during {outcome['stage']}. Read vita-build.log."}]:
            finding("blocker", "Build error", describe_error(error))
        hint = _hint(errors, kept if draft or outcome.get("overlay") else None)
        if hint:
            finding("info", "Likely cause", hint)
    for note in outcome.get("notes", [])[:5]:
        finding("info", "Build note", note)
    if outcome.get("warning_count"):
        finding("info", "Compiler warnings", f"{outcome['warning_count']} warning line(s) are in vita-build.log.")

    source, tools, package = outcome.get("source") or {}, outcome.get("tools", {}), outcome.get("package") or {}
    details = [
        f"Porter:        {tools.get('porter', 'unknown')} (vita build, native VitaSDK)",
        f"Compiler:      {tools.get('gcc', 'not run')}",
        f"CMake:         {tools.get('cmake', 'not run')}",
        f"VitaSDK:       {tools.get('vitasdk', 'not found')}",
        f"Source files:  {source.get('files', 0)} ({source.get('bytes', 0):,} bytes)",
        f"Source SHA-256: {source.get('sha256', 'not copied')}",
        f"Build time:    {outcome.get('seconds', 0):g} s",
    ]
    if source.get("skipped_links"):
        details.append(f"Links not copied: {source['skipped_links']}")
    if verdict == "built":
        details += ["", f"Package:       {package_path}", f"VPK SHA-256:   {package.get('sha256', '')}"]
    if errors:
        details += ["", "Errors:", *[f"  {describe_error(error)}" for error in errors[:30]]]
    now = datetime.now(timezone.utc)
    return {
        "schema": 1,
        "id": f"{now.strftime('%Y%m%dT%H%M%SZ')}-source-{uuid.uuid4().hex[:8]}",
        "kind": "source",
        "title": "Package build",
        "created_at": utc_now(),
        "artifact": artifact,
        "artifact_after": artifact,
        "status": "complete",
        "error": None,
        "summary": f"{VERDICTS[verdict]} · {outcome.get('seconds', 0):g} s · {outcome.get('warning_count', 0)} warning line(s)",
        "blockers": blockers,
        "findings": findings,
        "capabilities": [
            {"level": "experimental", "name": "VitaSDK build",
             "detail": "Builds a project's Vita target, drafting one for simple CMake-free or PC projects. "
                       "It does not port code."},
            {"level": "unknown", "name": "Runtime behaviour",
             "detail": "A successful build does not show that the game runs. Test the package."},
        ],
        "details_text": "\n".join(details),
        "limitations": [
            "Libraries must already be in your VitaSDK; nothing is downloaded or installed by VitaForge.",
            "A copy of the folder is built, so files outside the folder are not available to it.",
        ],
        "data": {"type": "package-build", "verdict": verdict, "outcome": outcome, "package_path": package_path},
    }
