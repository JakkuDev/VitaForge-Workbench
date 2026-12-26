"""Have Linux (Landlock, which needs no rights and no install) refuse this process every file it was not given.

Used for builds with an AI's changes. A compiler can be made to read any file (there are many ways to write an include),
and what it read could end in the program, or in an error that goes back to the AI. Here the kernel says no instead.
"""
from __future__ import annotations

import ctypes
import os
import stat

_CREATE, _ADD, _RESTRICT = 444, 445, 446  # the same numbers on every kind of processor
_NO_NEW_PRIVS = 38
_EXECUTE, _WRITE, _READ, _LIST = 1, 2, 4, 8
_EVERYTHING = (1 << 13) - 1  # what the first version (Linux 5.13) knows; a file moved to another folder has to be copied
_TRUNCATE = 1 << 14  # since version 3 (Linux 6.2)
_FOR_A_FILE = _EXECUTE | _WRITE | _READ | _TRUNCATE
# What compilers and CMake need. Not all of /etc, /proc or /dev: those say who the user is and what else is running.
SYSTEM = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc/ld.so.cache", "/etc/ld.so.preload")
DEVICES = ("/dev/null", "/dev/zero", "/dev/full", "/dev/random", "/dev/urandom")
_KEPT = {"PATH", "VITASDK", "LANG", "TERM", "CMAKE_BUILD_PARALLEL_LEVEL"}


class _Ruleset(ctypes.Structure):
    _fields_ = [("access", ctypes.c_uint64)]


class _Rule(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("access", ctypes.c_uint64), ("folder", ctypes.c_int32)]


def _call(number: int, *args) -> int:
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    value = libc.syscall(ctypes.c_long(number), *args)
    if value < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    return value


def version() -> int:
    """0 where Linux can't do this."""
    try:
        return _call(_CREATE, None, ctypes.c_size_t(0), ctypes.c_uint32(1))
    except (OSError, AttributeError, TypeError):
        return 0


def restrict(read: list[str], write: list[str]) -> None:
    """From here on this process, and all it starts, can open only what is in these folders. There is no way back."""
    everything = _EVERYTHING | (_TRUNCATE if version() >= 3 else 0)
    wanted = _Ruleset(everything)
    rules = _call(_CREATE, ctypes.byref(wanted), ctypes.c_size_t(ctypes.sizeof(wanted)), ctypes.c_uint32(0))
    try:
        for paths, access in (([*SYSTEM, *read], _EXECUTE | _READ | _LIST), (DEVICES, _READ | _WRITE), (write, everything)):
            for path in paths:
                try:
                    handle = os.open(path, os.O_PATH | os.O_CLOEXEC)
                except FileNotFoundError:
                    continue
                try:
                    allowed = access if stat.S_ISDIR(os.fstat(handle).st_mode) else access & _FOR_A_FILE
                    rule = _Rule(allowed, handle)
                    _call(_ADD, ctypes.c_int(rules), ctypes.c_int(1), ctypes.byref(rule), ctypes.c_uint32(0))
                finally:
                    os.close(handle)
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(_NO_NEW_PRIVS, 1, 0, 0, 0):
            raise OSError(ctypes.get_errno(), "prctl")
        _call(_RESTRICT, ctypes.c_int(rules), ctypes.c_uint32(0))
    finally:
        os.close(rules)


def clean_environment(home: str) -> dict[str, str]:
    """Only what a build needs: the rest can hold keys. For starting the process with, since what a process was started
    with stays in its memory, where the programs it starts can read it."""
    kept = {name: value for name, value in os.environ.items() if name in _KEPT or name.startswith("LC_")}
    return {**kept, "HOME": home, "TMPDIR": home}
