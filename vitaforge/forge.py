"""VitaForge entry point and compatibility wrappers for the original preview functions.

Selected executables and archives are data only. The build command is disabled: it must not
reach into another checkout or run imported binaries. Building is done from the desktop app.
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
    "The build command is disabled. To build a Vita package, open the desktop app, attach the source "
    "folder and choose Build package."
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


def convert_images(args: list[str]) -> int:
    """forge.py images: shrink and compress a game's images. Needs requirements-images.txt."""
    import argparse

    deps = str(HERE / "deps")
    if deps not in sys.path:
        sys.path.append(deps)
    from vitaforge.textures.recipe import RecipeError, bundled, load_recipe

    parser = argparse.ArgumentParser(
        prog="forge.py images", description="Shrink and compress a game's images for the PS Vita.")
    parser.add_argument("images", type=Path, help="the game's images folder (only read, never changed)")
    parser.add_argument("output", type=Path, help="a new or empty folder for the result")
    parser.add_argument("--recipe", default="plain",
                        help=f"{', '.join(bundled())}, or the path of your own recipe file (default: plain)")
    try:
        options = parser.parse_args(args)
    except SystemExit as exc:
        return int(exc.code or 0)
    try:
        from vitaforge.textures.convert import ConvertError, convert_folder, summary
    except ImportError as exc:
        print(f"The image converter needs two extra packages ({exc}).\n"
              "Install them with: python -m pip install --target vitaforge/deps -r vitaforge/requirements-images.txt",
              file=sys.stderr)
        return 2

    # A name the console's character set lacks must not stop the summary; show its code instead.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")

    def progress(done: int, total: int) -> None:
        if done == total or done % 100 == 0:
            print(f"{done} of {total} images", file=sys.stderr)

    try:
        report = convert_folder(options.images, options.output, load_recipe(options.recipe), progress)
    except (ConvertError, RecipeError, OSError) as exc:
        print(f"Could not convert the images: {exc}", file=sys.stderr)
        return 1
    print(summary(report))
    print(f"Saved in {options.output}")
    return 1 if report["failed"] else 0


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
            "  python vitaforge/forge.py images <dir> <output> [--recipe endless-sky]\n"
            "                                            shrink and compress a game's images for the Vita\n"
            "To build a Vita package, use Build package in the desktop app."
        )
        return 0
    mode = args[0]
    if mode == "build":
        print(BUILD_DISABLED, file=sys.stderr)
        return 2
    if mode == "images":
        return convert_images(args[1:])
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
