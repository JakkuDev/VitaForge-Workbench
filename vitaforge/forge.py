"""VitaForge entry point and compatibility wrappers for the original preview functions.

Selected executables and archives are data only. P0 build actions are disabled: they must not
reach into another checkout or run imported binaries.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from vitaforge.core.inspections import run_inspection  # noqa: E402

BUILD_DISABLED = (
    "Build actions are disabled in the P0 workbench. Builds must be run from their own checkout "
    "using its documented scripts; run ./v05/test.sh and ./v05/build.sh directly."
)


def _completed_text(kind: str, path: str | Path) -> str:
    result = run_inspection(kind, path)
    if result["status"] == "error":
        raise ValueError(result.get("error") or result.get("summary") or "Inspection failed")
    return result["details_text"]


def inspect_pe(path: str | Path) -> str:
    """Preserve the original preview's plain-text PE inspection output."""
    return _completed_text("executable", path)


def package(path: str | Path) -> str:
    """Preserve the original preview's plain-text VPK check output."""
    return _completed_text("vpk", path)


def source(path: str | Path) -> str:
    """Preserve the original preview's plain-text source scan output."""
    return _completed_text("source", path)


def build() -> str:
    """The hard-coded cross-worktree build is intentionally disabled."""
    raise RuntimeError(BUILD_DISABLED)


def desktop() -> None:
    from vitaforge.ui.app import run
    run()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        desktop()
        return 0
    if args[0] in ("-h", "--help"):
        print(
            "VitaForge desktop preview\n"
            "  python vitaforge/forge.py                 launch the desktop workbench\n"
            "  python vitaforge/forge.py source <dir>    scan a source folder (text)\n"
            "  python vitaforge/forge.py pe <file>       inspect an EXE/DLL (text)\n"
            "  python vitaforge/forge.py vpk <file>      validate a VPK (text)\n"
            "Build actions are disabled in P0."
        )
        return 0
    mode = args[0]
    if mode == "build":
        print(BUILD_DISABLED, file=sys.stderr)
        return 2
    wrappers = {"source": source, "pe": inspect_pe, "vpk": package}
    if mode not in wrappers:
        print(f"Unknown mode: {mode}. Use --help for usage.", file=sys.stderr)
        return 2
    if len(args) != 2:
        print(f"Usage: forge.py {mode} <path>", file=sys.stderr)
        return 2
    try:
        print(wrappers[mode](Path(args[1])))
    except (ValueError, RuntimeError) as exc:
        print(f"Could not complete check: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
