"""Turn a build outcome into a saved result. Running the build is in vitaforge/builder."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from .projects import utc_now

VERDICTS = {"built": "Built", "failed": "Build failed"}


def _hint(errors: list[dict]) -> str | None:
    for error in errors:
        missing = re.search(r"([\w./+-]+\.(?:h|hpp|hh)): No such file or directory", error.get("message", ""))
        if missing:
            return (f"The compiler could not find {missing.group(1)}. It may be a library that is not in your "
                    "VitaSDK, or a file missing from this folder. VitaForge does not install anything.")
    return None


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
        for note in draft.get("notes", [])[:8]:
            finding("info", "Draft note", note)
    elif outcome.get("overlay"):  # an earlier draft, possibly edited since
        finding("info", "Draft Vita build", f"Built with the files in this project's {kept} folder.")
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
        hint = _hint(errors)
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
