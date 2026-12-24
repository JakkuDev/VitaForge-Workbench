"""The temporary folder of one background job, and what happens to it when the app is closed by force."""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from pathlib import Path

from .locks import FileLock

PREFIX = "vitaforge-inspection-"
LOCK_NAME = "in-use.lock"
# A folder this new may belong to a window that has not locked it yet.
NEW_SECONDS = 10
# Folders without a lock file come from older versions, whose longest job is well under a day.
UNLOCKED_SECONDS = 24 * 60 * 60


class JobFolder:
    """A temporary folder that is locked for as long as the app that made it is running."""

    def __init__(self):
        self._folder = tempfile.TemporaryDirectory(prefix=PREFIX)
        self.name = self._folder.name
        try:
            self._lock = FileLock(Path(self.name) / LOCK_NAME)
            self._lock.acquire()
        except BaseException:
            self._folder.cleanup()
            raise

    def cleanup(self) -> None:
        self._lock.close()  # Windows cannot delete an open file
        try:
            self._folder.cleanup()
        except OSError:
            pass  # still open somewhere; the next start removes it, and the job's result must not be lost for it


def remove_abandoned(parent: Path | None = None) -> int:
    """Delete job folders whose app is gone. Anything in use, or that cannot be judged, is left alone."""
    removed = 0
    try:
        folders = [path for path in Path(parent or tempfile.gettempdir()).glob(PREFIX + "*")
                   if path.is_dir() and not path.is_symlink()]
    except OSError:
        return 0
    for folder in folders:
        try:
            age = time.time() - folder.stat().st_mtime
            if (folder / LOCK_NAME).is_file():
                if age < NEW_SECONDS:
                    continue
                lock = FileLock(folder / LOCK_NAME)
                abandoned = lock.acquire()
                lock.close()
            else:
                abandoned = age >= UNLOCKED_SECONDS
        except OSError:
            continue
        if abandoned:
            shutil.rmtree(folder, ignore_errors=True)
            removed += not folder.exists()
    return removed


def discard(folder: Path) -> None:
    """Delete a job folder from inside its worker, when there is no app left to do it."""
    if folder.name.startswith(PREFIX):
        shutil.rmtree(folder, ignore_errors=True)


def watch_app(when_gone) -> None:
    """Call when_gone, on another thread, once the app holding the other end of standard input has gone."""

    def watch():
        try:
            while os.read(0, 1):  # not sys.stdin, whose lock a blocked read would hold while Python exits
                pass
        except OSError:
            return  # there is no input to watch
        when_gone()

    threading.Thread(target=watch, daemon=True).start()
