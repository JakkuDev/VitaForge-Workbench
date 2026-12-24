"""Locks between VitaForge processes on one PC. The system releases a lock when its owner exits, however it exits,
so a crash never leaves one behind."""
from __future__ import annotations

import os
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

SAVE_WAIT_SECONDS = 10
BUSY_WAIT_SECONDS = 3


def when_free(action):
    """Do something to a file or folder, trying again for a while if Windows refuses because another window, a
    virus scanner or the like has it open. Such uses last milliseconds; other systems allow them."""
    until = time.monotonic() + BUSY_WAIT_SECONDS
    while True:
        try:
            return action()
        except PermissionError:
            if os.name != "nt" or time.monotonic() >= until:
                raise
        time.sleep(0.01)


class FileLock:
    def __init__(self, path: Path):
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        self._handle: int | None = os.open(path, flags, 0o600)

    def acquire(self, wait: float = 0) -> bool:
        until = time.monotonic() + wait
        while True:
            try:
                if os.name == "nt":
                    msvcrt.locking(self._handle, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(self._handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError:
                if time.monotonic() >= until:
                    return False
            time.sleep(0.01)

    def close(self) -> None:
        """Release the lock, if held. The file itself stays."""
        if self._handle is not None:
            os.close(self._handle)
            self._handle = None


@contextmanager
def saving():
    """Hold the one lock every window takes to change a project file. It is in the local temporary folder because
    a project may be on a WSL or network share, where locks are not dependable."""
    user = f"-{os.getuid()}" if hasattr(os, "getuid") else ""
    lock = FileLock(Path(tempfile.gettempdir()) / f"vitaforge-save{user}.lock")
    try:
        if not lock.acquire(SAVE_WAIT_SECONDS):
            raise TimeoutError("Another VitaForge window is still saving. Try again in a moment.")
        yield
    finally:
        lock.close()
