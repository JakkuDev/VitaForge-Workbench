"""Removing a project's files: which ones are VitaForge's to remove, and moving them to the Windows Recycle Bin.

Nothing here deletes for good. Where there is no Recycle Bin, the files are left for the user to delete.
"""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .ai_changes import FOLDER as AI_FIXES_DIR
from .port_draft import DRAFT_DIR
from .projects import STATE_DIR_NAME, Project, ProjectChanged, ProjectError, ProjectStore

# What VitaForge makes in a project folder. The project's own record is last, so that a move that stops part-way
# leaves a project that still opens.
MADE = ("packages", DRAFT_DIR, AI_FIXES_DIR, STATE_DIR_NAME)
_FIXED_DRIVE, _JUNCTION = 3, 0xA0000003


@dataclass(frozen=True)
class Removal:
    """What goes if this project's files are removed."""
    root: Path
    project_id: str
    going: tuple[str, ...]  # names in the project folder
    staying: tuple[str, ...]

    @property
    def whole_folder(self) -> bool:
        return not self.staying

    @property
    def paths(self) -> list[Path]:
        return [self.root] if self.whole_folder else [self.root / name for name in self.going]


def _is_link(path: Path) -> bool:
    found = path.lstat()  # Path.is_junction needs Python 3.12
    return stat.S_ISLNK(found.st_mode) or getattr(found, "st_reparse_tag", 0) == _JUNCTION


def plan(project: Project) -> Removal:
    """Only what VitaForge made goes. The folder itself goes if there is nothing else in it."""
    game = [Path(project.artifacts[kind]["path"]) for kind in ("source", "executable") if kind in project.artifacts]
    try:
        found = sorted(entry.name for entry in project.root.iterdir())
        going = tuple(name for name in MADE if name in found and not _is_link(project.root / name)
                      and not any(path.is_relative_to(project.root / name) for path in game))
    except OSError as exc:
        raise ProjectError(f"Could not read the project folder: {exc}") from exc
    return Removal(project.root, project.id, going, tuple(name for name in found if name not in going))


def has_recycle_bin(folder: Path) -> bool:
    """Whether a folder is on one of this PC's own drives. Network, WSL and most USB drives have no Recycle Bin."""
    if os.name != "nt" or folder.drive.startswith("\\"):
        return False
    import ctypes
    return ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(folder.anchor)) == _FIXED_DRIVE


def recycle(paths: list[Path], window: int = 0) -> None:
    """Move files and folders to the Recycle Bin. Windows shows its own message, over `window`, if something is in
    use, and asks first if it would have to delete something for good."""
    if not paths or not all(path.is_absolute() and has_recycle_bin(path) for path in paths):
        raise ProjectError("These files are not on a drive with a Recycle Bin.")
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            _pack_ = 1  # as in shellapi.h
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                    ("pTo", ctypes.c_void_p), ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    delete, allow_undo, no_confirmation, want_nuke_warning = 3, 0x40, 0x10, 0x4000
    names = ctypes.create_unicode_buffer("\0".join(map(str, paths)) + "\0")  # the buffer adds the second null
    operation = Operation(window or None, delete, ctypes.addressof(names), None,
                          allow_undo | no_confirmation | want_nuke_warning, False, None, None)
    run = ctypes.windll.shell32.SHFileOperationW
    run.argtypes, run.restype = [ctypes.POINTER(Operation)], ctypes.c_int
    code = run(ctypes.byref(operation))
    if code or operation.fAnyOperationsAborted or any(os.path.lexists(path) for path in paths):
        raise ProjectError("Windows did not move all of the files to the Recycle Bin. One of them may be open in another "
                           "program. The project is still in your list."
                           + (f" (Windows code {code:#x}.)" if code else ""))


def remove_files(store: ProjectStore, agreed: Removal, window: int = 0) -> None:
    """Move what the user agreed to, if that is still what is there."""
    with store.saving():
        project = store.open(agreed.root)
        if project.id != agreed.project_id or plan(project) != agreed:
            raise ProjectChanged("What is in the project folder has just changed, so nothing was removed. "
                                 "Choose Remove project again to see what would go now.")
        recycle(agreed.paths, window)
