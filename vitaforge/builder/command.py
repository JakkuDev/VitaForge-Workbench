"""The command that starts a build: directly on Linux, through WSL on Windows."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("linux_build.py")


_SHARE = re.compile(r"^//(?:wsl\.localhost|wsl\$)/([^/]+)(/.*)?$", re.IGNORECASE)


def wsl_distribution(paths) -> str | None:
    """The distribution these folders are inside, from \\\\wsl.localhost\\<name>; None when none is."""
    names: dict[str, str] = {}
    for path in paths:
        share = _SHARE.match(str(path).replace("\\", "/"))
        if share:
            names.setdefault(share.group(1).lower(), share.group(1))
    if len(names) > 1:
        raise ValueError(f"These folders are in different WSL distributions ({' and '.join(sorted(names.values()))}). "
                         "A build runs in one, so copy them into the same one or onto a Windows drive.")
    return next(iter(names.values()), None)


def linux_path(path: str | Path) -> str:
    """A Windows path as WSL sees it. A share path is only right inside its own distribution."""
    text = str(path).replace("\\", "/")
    share = _SHARE.match(text)
    if share:
        return share.group(2) or "/"
    drive = re.match(r"^([A-Za-z]):(/.*)?$", text)
    if drive:
        return f"/mnt/{drive.group(1).lower()}{drive.group(2) or '/'}"
    if text.startswith("//"):
        raise ValueError("Builds cannot read from a network share. Copy the source to a local drive.")
    return text


def build_command(request: Path, windows: bool | None = None, paths=()) -> list[str]:
    windows = os.name == "nt" if windows is None else windows
    if windows:
        name = wsl_distribution([*paths, request, SCRIPT])
        return ["wsl.exe", *(["-d", name] if name else []), "-e", "python3", "-B", linux_path(SCRIPT), linux_path(request)]
    return [sys.executable, "-B", str(SCRIPT), str(request)]
