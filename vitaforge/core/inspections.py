"""Read-only inspection services for source folders, Windows executables and VPK packages.

Selected binaries and archives are treated as untrusted data. Nothing in this module executes
them or installs tools.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path

from .limits import DEFAULT_LIMITS, Limits, human_bytes
from .projects import Project, describe_error, load_toml_config

# The vendored ps-vita-porter subset and the optional pefile target live beside the app.
_VITA_HOME = Path(__file__).resolve().parent.parent
for _path in (_VITA_HOME / "vendor", _VITA_HOME / "deps"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from vita_porter import scan, vpk  # noqa: E402

from . import runtime_risks  # noqa: E402  (needs the vendor path added above)

CAPABILITY_LEVELS = ("supported", "experimental", "unsupported", "unknown")
SEVERITIES = ("blocker", "warning", "info", "pass")
KIND_LABELS = {"source": "Source", "executable": "Executable", "vpk": "VPK package"}
DEPENDENCY_GROUPS = [
    ("Graphics", re.compile(r"d3d|ddraw|dxgi|opengl|gdi32")),
    ("Audio", re.compile(r"dsound|xaudio|winmm")),
    ("Input", re.compile(r"xinput|dinput")),
    ("Windows services", re.compile(r"user32|kernel32|advapi32")),
]


class InspectionError(ValueError):
    """The selected input could not be inspected within local safety limits."""


def _finding(severity: str, category: str, message: str) -> dict:
    return {"severity": severity, "category": category, "message": str(message)}


def _capability(level: str, name: str, detail: str) -> dict:
    return {"level": level, "name": name, "detail": str(detail)}


def _blockers(findings: list[dict]) -> list[str]:
    return [finding["message"] for finding in findings if finding["severity"] == "blocker"]


def _clean_name(value: object, fallback: str, limit: int = 200) -> str:
    if isinstance(value, bytes):
        text = value.decode("utf-8", errors="replace")
    elif isinstance(value, str):
        text = value
    else:
        return fallback
    text = "".join(ch if ch.isprintable() else "?" for ch in text.replace("\x00", ""))
    text = text.strip()
    return text[:limit] if text else fallback


def _artifact_path(path: str | Path) -> Path:
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists():
        raise InspectionError("The selected attachment no longer exists.")
    return resolved


_NAMED_IN_MESSAGE = 20


def _files_not_read(not_read: dict, limits: Limits) -> str:
    """Say which source files were passed over and why, or "" when none were."""
    total = not_read["files_total"]
    if not total:
        return ""
    reasons: dict[str, list[str]] = {}
    for item in not_read["files"]:
        if item["reason"] == "too large":
            why = f"Larger than the {human_bytes(limits.max_source_file_bytes)} limit for one file"
            name = f"{item['path']} ({human_bytes(item['bytes'])})"
        else:
            why, name = "Could not be opened", item["path"]
        reasons.setdefault(why, []).append(name)
    message = (f"{total:,} source file{'s were' if total != 1 else ' was'} not read, so nothing in "
               f"{'them' if total != 1 else 'it'} is included in these results.")
    named = 0
    for why, names in reasons.items():
        shown = names[:max(0, _NAMED_IN_MESSAGE - named)]
        named += len(shown)
        if shown:
            message += f" {why}: {', '.join(shown)}."
    if total > named:
        message += f" {total - named:,} more are not named here."
    return message


def _folders_not_read(not_read: dict) -> str:
    total = not_read["folders_total"]
    if not total:
        return ""
    reasons: dict[str, list[str]] = {}
    for item in not_read["folders"][:_NAMED_IN_MESSAGE]:
        reasons.setdefault(item["reason"], []).append(item["path"])
    message = "No code was read from these folders."
    for why, names in reasons.items():
        message += f" {why[0].upper()}{why[1:]}: {', '.join(names)}."
    if total > _NAMED_IN_MESSAGE:
        message += f" {total - _NAMED_IN_MESSAGE:,} more are not named here."
    return message + " If your game's own code is in one of them, move it out and check again."


def inspect_source(path: str | Path, limits: Limits | None = None) -> dict:
    limits = limits or DEFAULT_LIMITS
    root = _artifact_path(path)
    if not root.is_dir():
        raise InspectionError("Source inspection needs a folder.")
    report = scan.scan(
        root, max_config_bytes=limits.max_config_bytes,
        max_workspace_bytes=limits.max_workspace_bytes,
        max_entries=limits.max_source_entries,
        max_source_bytes=limits.max_source_file_bytes,
        max_asset_entries=limits.max_source_asset_entries,
        max_image_bytes=limits.max_source_image_bytes,
        max_read_bytes=limits.max_source_read_bytes,
        skip_large=True,
    )
    report["vita_runtime_risks"] = runtime_risks.check(root, limits)
    # Ensure the structured payload is valid JSON before it is offered for persistence.
    json.dumps(report, allow_nan=False)
    details = scan.format_report(report)
    if report["vita_runtime_risks"]:
        details += "\n\nVita runtime risks (SDL_Renderer):\n" + "\n".join(
            f"  [{risk['id']}] " + runtime_risks.describe(risk).replace("\n", "\n    ")
            for risk in report["vita_runtime_risks"])
    files_note = _files_not_read(report["not_read"], limits)
    folders_note = _folders_not_read(report["not_read"])
    if files_note or folders_note:
        details += "\n\nNot read:\n" + "\n".join(f"  {note}" for note in (files_note, folders_note) if note)

    findings: list[dict] = []
    stop = report.get("stop")
    if isinstance(stop, dict) and stop.get("tell_the_user"):
        findings.append(_finding("blocker", "Port blocked", str(stop["tell_the_user"])))
    for blocker in report.get("blockers", []):
        findings.append(_finding("blocker", "Port blocker", str(blocker)))
    for item in report.get("findings", []):
        findings.append(_finding("warning", "Compatibility finding", str(item)))
    for risk in report["vita_runtime_risks"]:
        findings.append(_finding(
            risk["severity"], f"Vita runtime risk: {risk['title']}", runtime_risks.describe(risk)))
    if not findings:
        findings.append(_finding(
            "info", "Static scan",
            "No immediate blockers were reported by the static source scan. This does not establish that the project will build or run on Vita.",
        ))

    findings += [_finding("info", "Good to know", str(item)) for item in report["notes"]]
    if files_note:  # after what blocks a port, ahead of the rest: it says how far the rest can be trusted
        findings.insert(len(_blockers(findings)), _finding("warning", "Source files not read", files_note))
    if folders_note:
        findings.append(_finding("info", "Folders not read", folders_note))

    project = report.get("project", {})
    languages = ", ".join(f"{name} ({count} files)" for name, count in project.get("languages", {}).items()) or "no recognised source"
    builds = ", ".join(project.get("build_systems", [])) or "none found"
    blocker_count = len(_blockers(findings))
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    summary = f"{languages} · build: {builds} · {blocker_count} blocker(s), {warning_count} finding(s)"
    unread = report["not_read"]["files_total"]
    if unread:
        summary += f" · {unread:,} file{'s' if unread != 1 else ''} not read"

    capabilities = [
        _capability("supported", "Source project inspection",
                    "Scans source files, build metadata, dependencies, assets and portability risks with the vendored ps-vita-porter scanner."),
        _capability("unsupported", "Automatic source porting",
                    "Inspection only reads the source. Build package can build a VPK, and drafts a Vita build when the source has none. "
                    "A draft adds its own files to a copy of the source and can redirect some of the game's calls to them; it does "
                    "not edit the game's code. VitaForge does not install build tools or libraries, or put anything on a physical "
                    "Vita. Test in emulator does install the package, in Vita3K."),
        _capability("unknown", "Runtime and hardware compatibility",
                    "Static heuristics cannot prove that a port will compile, run correctly or behave the same on Vita hardware."),
    ]
    passed_over = bool(files_note or folders_note)
    limitations = [
        "Static source heuristics only: matches can miss conditional code and generate false positives.",
        f"Scanner limits: up to 40,000 files; a source file over {human_bytes(limits.max_source_file_bytes)} is "
        "not read, and generated and build folders are not entered. "
        + ("The findings list what was left out this time." if passed_over else "Nothing was left out for those reasons this time.")
        + " Version control folders are never read or listed.",
        "No project code was compiled or executed during this inspection.",
    ]
    return {
        "status": "complete",
        "summary": summary,
        "findings": findings,
        "blockers": _blockers(findings),
        "capabilities": capabilities,
        "details_text": details,
        "data": report,
        "limitations": limitations,
    }


def _safe_machine_name(machine: object) -> str:
    names = {332: "x86", 34404: "x64", 43620: "ARM64", 452: "ARM", 448: "ARM", 512: "IA64"}
    return names.get(machine, f"machine 0x{machine:x}" if isinstance(machine, int) else "unknown")


def _parse_pe(path: Path, limits: Limits) -> dict:
    try:
        pefile = importlib.import_module("pefile")
    except ImportError as exc:
        raise InspectionError(
            "pefile is not installed. Install vitaforge/requirements.txt into the local dependency folder; "
            "VitaForge will not install it automatically."
        ) from exc
    try:
        with pefile.PE(str(path), fast_load=True) as pe:
            pe.parse_data_directories(directories=[1, 13, 14])  # import, delay import, CLR
            machine = pe.FILE_HEADER.Machine
            directories = pe.OPTIONAL_HEADER.DATA_DIRECTORY
            clr = directories[14] if len(directories) > 14 else None
            managed = bool(clr and (getattr(clr, "VirtualAddress", 0) or getattr(clr, "Size", 0)))
            modules: dict[str, set[str]] = {}
            functions_truncated = False
            libraries_truncated = False
            total_names = 0

            for key in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
                for lib in getattr(pe, key, []) or []:
                    dll = _clean_name(getattr(lib, "dll", None), "unknown.dll").lower()
                    if dll not in modules:
                        if len(modules) >= limits.max_import_libraries:
                            libraries_truncated = True
                            continue
                        modules[dll] = set()
                    for imported in getattr(lib, "imports", []) or []:
                        if len(modules[dll]) >= limits.max_imports_per_library or total_names >= limits.max_imports_total:
                            functions_truncated = True
                            break
                        raw_name = getattr(imported, "name", None)
                        if raw_name:
                            name = _clean_name(raw_name, "?")
                        else:
                            ordinal = getattr(imported, "ordinal", None)
                            name = f"#{ordinal}" if ordinal is not None else "?"
                        if name not in modules[dll]:
                            modules[dll].add(name)
                            total_names += 1
    except InspectionError:
        raise
    except Exception as exc:  # pefile raises several parser-specific exception types
        raise InspectionError(f"The selected file could not be read as a PE executable: {exc}") from exc

    return {
        "machine_code": machine,
        "cpu": _safe_machine_name(machine),
        "managed": managed,
        "modules": {name: sorted(names) for name, names in sorted(modules.items())},
        "libraries_truncated": libraries_truncated,
        "functions_truncated": functions_truncated,
    }


def _pe_details(path: Path, parsed: dict) -> tuple[str, dict[str, list[str]]]:
    modules = parsed["modules"]
    categories: dict[str, list[str]] = {}
    for group, pattern in DEPENDENCY_GROUPS:
        found = [dll for dll in modules if pattern.search(dll)]
        if found:
            categories[group] = found
    lines = [
        path.name,
        f"{parsed['cpu']}   |   {'CLR header present' if parsed['managed'] else 'No CLR header detected'}   |   "
        f"{len(modules)} imported libraries",
        "",
    ]
    if parsed["managed"] or parsed["machine_code"] != 332:
        lines.append("Outside the 32-bit native x86 prototype. Look for portable source.")
    else:
        lines.append("32-bit x86 candidate. The probe translator accepts ELF objects only.")
    lines += ["No executable conversion. Static imports can miss dynamically loaded APIs.", ""]
    for group, found in categories.items():
        lines.append(f"{group} dependencies    {', '.join(found)}")
    lines += ["", "IMPORT INVENTORY"]
    for dll, names in modules.items():
        lines.append(f"{dll}  ({len(names)})\n  {', '.join(names)}")
    return "\n".join(lines), categories


def inspect_executable(path: str | Path, limits: Limits | None = None) -> dict:
    lim = limits or DEFAULT_LIMITS
    target = _artifact_path(path)
    if not target.is_file():
        raise InspectionError("Executable inspection needs a file.")
    size = target.stat().st_size
    if size > lim.max_executable_bytes:
        raise InspectionError(
            f"The executable is {human_bytes(size)}, above the local inspection limit of "
            f"{human_bytes(lim.max_executable_bytes)}."
        )
    parsed = _parse_pe(target, lim)
    details, categories = _pe_details(target, parsed)
    modules = parsed["modules"]
    findings: list[dict] = []

    if parsed["managed"]:
        findings.append(_finding(
            "blocker", "Architecture",
            "CLR/.NET executable detected: outside the native 32-bit x86 recompiler prototype.",
        ))
    elif parsed["machine_code"] != 332:
        findings.append(_finding(
            "blocker", "Architecture",
            f"{parsed['cpu']} executable detected: outside the current 32-bit x86 recompiler prototype.",
        ))
    else:
        findings.append(_finding(
            "info", "Architecture",
            "32-bit x86 executable identified. This is only a static candidate classification: the experimental "
            "prototype translates narrow ELF-object probes, not Windows PE files.",
        ))
    if parsed["libraries_truncated"] or parsed["functions_truncated"]:
        findings.append(_finding(
            "warning", "Inspection limit",
            "The static import inventory was truncated at the configured local inspection limits.",
        ))
    for group, found in categories.items():
        findings.append(_finding("info", "Dependencies", f"{group} libraries imported: {', '.join(found)}."))
    if not modules:
        findings.append(_finding("info", "Imports", "No static import libraries were reported."))

    capabilities = [_capability(
        "supported", "PE metadata inspection",
        "Reads architecture, CLR header presence and static imports without executing the file.",
    )]
    if parsed["managed"] or parsed["machine_code"] != 332:
        capabilities.append(_capability(
            "unsupported", "Automatic recompilation for this executable",
            "This binary is outside the current 32-bit x86 prototype. A source-level port may still be possible.",
        ))
    else:
        capabilities.append(_capability(
            "experimental", "32-bit x86 recompiler path",
            "Candidate only. The separate experimental core handles narrow 32-bit x86 ELF-object probes, not "
            "Windows PE executables, and it is not connected to this preview.",
        ))
    capabilities += [
        _capability("unsupported", "Executing imported binaries",
                    "VitaForge treats selected executables as data and never launches them."),
        _capability("unknown", "Instruction-level and runtime coverage",
                    "This inspection does not disassemble code. Static imports can miss dynamically loaded APIs, and packed or "
                    "obfuscated binaries may be misinterpreted."),
    ]
    kind = "managed CLR" if parsed["managed"] else "native"
    summary = f"{parsed['cpu']} {kind} executable · {len(modules)} imported libraries"
    limitations = [
        "No executable code was run or emulated.",
        "Only static import and delay-import tables are reported; dynamic loading and runtime behaviour are unknown.",
        f"Local inspection limits: executable up to {human_bytes(lim.max_executable_bytes)}, "
        f"{lim.max_import_libraries} libraries and {lim.max_imports_total} imported names.",
        "Architecture and CLR findings describe the current recompiler prototype, not whether a port is impossible.",
    ]
    return {
        "status": "complete",
        "summary": summary,
        "findings": findings,
        "blockers": _blockers(findings),
        "capabilities": capabilities,
        "details_text": details,
        "data": {
            "cpu": parsed["cpu"],
            "machine_code": parsed["machine_code"],
            "managed": parsed["managed"],
            "imported_library_count": len(modules),
            "libraries": [
                {"name": dll, "functions": names, "function_count": len(names)} for dll, names in modules.items()
            ],
            "categories": categories,
            "imports_truncated": parsed["libraries_truncated"] or parsed["functions_truncated"],
            "file_size": size,
        },
        "limitations": limitations,
    }


_HOME_SCREEN_FILES = [name for name in vpk.REQUIRED if name not in ("eboot.bin", "sce_sys/param.sfo")]


def _validate_archive(archive: zipfile.ZipFile, archive_size: int, limits: Limits) -> dict:
    entries = archive.infolist()
    if len(entries) > limits.max_archive_entries:
        raise InspectionError("Archive exceeds local inspection limits")
    uncompressed = sum(item.file_size for item in entries)
    if uncompressed > limits.max_archive_uncompressed_bytes:
        raise InspectionError("Archive exceeds local inspection limits")
    if len({item.filename.casefold() for item in entries}) != len(entries):
        raise InspectionError("Duplicate archive path")
    for item in entries:
        name = item.filename
        if "\\" in name or ":" in name or name.startswith("/") or ".." in name.split("/"):
            raise InspectionError("Unsafe archive path")
        if name == "eboot.bin" and item.file_size > limits.max_archive_eboot_bytes:
            raise InspectionError("eboot.bin exceeds the local inspection read limit")
        if name in vpk.REQUIRED and name != "eboot.bin" and item.file_size > limits.max_archive_metadata_bytes:
            raise InspectionError(f"{name} exceeds the local inspection read limit")
    bad = archive.testzip()
    if bad:
        raise InspectionError(f"Archive CRC error: {bad}")
    return {"entries": len(entries), "uncompressed_size": uncompressed, "archive_size": archive_size}


def inspect_vpk(
    path: str | Path,
    limits: Limits | None = None,
    project: Project | None = None,
    cfg: dict | None = None,
) -> dict:
    lim = limits or DEFAULT_LIMITS
    target = _artifact_path(path)
    if not target.is_file():
        raise InspectionError("VPK inspection needs a file.")

    config_note = None
    config_applied = cfg is not None and bool(cfg)
    if cfg is None and project is not None:
        cfg, config_note = load_toml_config(project, lim)
        config_applied = bool(cfg)
    cfg = cfg or {}

    try:
        with target.open("rb") as stream:
            archive_size = os.fstat(stream.fileno()).st_size
            if archive_size > lim.max_archive_bytes:
                raise InspectionError(
                    f"The archive is {human_bytes(archive_size)}, above the local inspection limit of "
                    f"{human_bytes(lim.max_archive_bytes)}."
                )
            with zipfile.ZipFile(stream) as archive:
                archive_info = _validate_archive(archive, archive_size, lim)
                result = vpk.check_archive(archive, target, archive_size, cfg)
    except zipfile.BadZipFile as exc:
        raise InspectionError("not a zip archive (a .vpk is a zip)") from exc
    except InspectionError:
        raise
    except SystemExit as exc:
        raise InspectionError("The VPK validator rejected the selected path.") from exc
    except Exception as exc:
        raise InspectionError(f"The VPK metadata could not be validated: {exc}") from exc

    sfo = result.get("param_sfo", {})
    eboot = result.get("eboot", {})
    findings: list[dict] = []
    if config_note:
        findings.append(_finding("warning", "Project configuration", config_note))
    # Without its home screen files a package still runs, so they must not look like a reason that it will not.
    unpictured = [name for name in _HOME_SCREEN_FILES if f"{name}: missing" in result.get("fails", [])]
    fails = [str(item) for item in result.get("fails", []) if item not in {f"{name}: missing" for name in unpictured}]
    for failure in fails:
        findings.append(_finding("blocker", "VPK validation", failure))
    if unpictured:
        findings.append(_finding(
            "warning", "Home screen pictures",
            "This package has no home screen pictures." if len(unpictured) == len(_HOME_SCREEN_FILES) else
            f"This package lacks {len(unpictured)} of its {len(_HOME_SCREEN_FILES)} home screen files: {', '.join(unpictured)}."))
        findings[-1]["message"] += (
            " That does not stop the game in the Vita3K emulator. A real Vita may show it without an icon; this has not "
            "been tried on one. If VitaForge made this package, use Build package again to add them.")
    for warning in result.get("warnings", []):
        findings.append(_finding("warning", "VPK validation", str(warning)))
    if result.get("ok") and not result.get("warnings"):
        findings.append(_finding("pass", "VPK validation", "Package structure and metadata checks passed."))
    if config_applied:
        findings.append(_finding("info", "Project configuration", "Cross-checked against the project's vita.toml settings."))

    lines = [
        target.name,
        "Archive CRC passed",
        "Package checks " + ("need attention" if fails or unpictured else "passed"),
        "Title ID  " + str(sfo.get("TITLE_ID", "unknown")),
        "Executable  " + str(eboot.get("mode", "unknown")),
        "",
        *["FAIL   " + item for item in fails],
        *[f"WARN   {name}: missing" for name in unpictured],
        *["WARN   " + str(item) for item in result.get("warnings", [])],
        "",
        "A minimal test can run in Vita3K with missing LiveArea files. Physical hardware remains unverified.",
    ]
    title_id = sfo.get("TITLE_ID") or "unknown title"
    mode = eboot.get("mode") or "unknown"
    summary = (
        f"Title {title_id} · {mode} eboot · {result.get('files', 0)} files · "
        f"{len(fails)} failure(s), {len(result.get('warnings', [])) + bool(unpictured)} warning(s)"
    )
    capabilities = [
        _capability(
            "supported", "VPK structure and metadata validation",
            "Checks archive safety, required files, eboot.bin, param.sfo, LiveArea files, asset mode and package size.",
        ),
        _capability(
            "unknown", "Vita3K launch compatibility",
            "This inspection did not run the package. A structurally valid package does not prove that it boots or plays "
            "correctly. To try it in Vita3K on Windows, use Test in emulator.",
        ),
        _capability(
            "unknown", "Physical PS Vita compatibility",
            "No physical hardware test was performed or recorded by this snapshot.",
        ),
    ]
    limitations = [
        "Structural and metadata validation only; package contents were not executed.",
        f"Local inspection limits: archive up to {human_bytes(lim.max_archive_bytes)}, "
        f"{human_bytes(lim.max_archive_uncompressed_bytes)} unpacked, {lim.max_archive_entries} entries.",
        "Vita3K and physical hardware behaviour are not tested by this inspection.",
        "Project cross-checks run only when a readable vita.toml exists in the project folder.",
    ]
    return {
        "status": "complete",
        "summary": summary,
        "findings": findings,
        "blockers": _blockers(findings),
        "capabilities": capabilities,
        "details_text": "\n".join(lines),
        "data": {
            "validation": result,
            "archive": archive_info,
            "config_applied": config_applied,
        },
        "limitations": limitations,
    }


def _error_result(kind: str, path: Path, message: str) -> dict:
    findings = [_finding("blocker", "Inspection error", message)]
    return {
        "status": "error",
        "error": message,
        "summary": "The selected artifact could not be inspected.",
        "findings": findings,
        "blockers": _blockers(findings),
        "capabilities": [_capability(
            "unknown", "Artifact inspection",
            "Analysis did not complete, so no compatibility conclusions can be drawn from this input.",
        )],
        "details_text": f"{path.name}\n\n{message}",
        "data": {},
        "limitations": ["The artifact was treated as data and was not executed."],
    }


def run_inspection(
    kind: str,
    path: str | Path,
    limits: Limits | None = None,
    project: Project | None = None,
) -> dict:
    """Inspect an artifact and return a structured result, including controlled failure results."""
    lim = limits or DEFAULT_LIMITS
    target = Path(path).expanduser().resolve()
    runners = {
        "source": lambda: inspect_source(target, lim),
        "executable": lambda: inspect_executable(target, lim),
        "vpk": lambda: inspect_vpk(target, lim, project=project),
    }
    if kind not in runners:
        raise InspectionError(f"Unknown inspection kind: {kind!r}.")
    try:
        return runners[kind]()
    except (InspectionError, scan.ScanLimitError) as exc:
        return _error_result(kind, target, str(exc))
    except (Exception, SystemExit) as exc:
        # A parser failure must still leave a usable report rather than crashing the workbench.
        return _error_result(kind, target, f"The inspection could not be finished. {describe_error(exc)}")
