"""Where the user's AI keys are kept: in Windows' own store for passwords, never in a file VitaForge writes.

Windows encrypts them for this Windows account, and lists each in Credential Manager under the name it is given here.
Other systems have no such store that is always there, so on those a key is forgotten when VitaForge closes.
"""
from __future__ import annotations

import ctypes
import os


class SessionKeys:
    """Keeps the key in memory only."""

    remembers = False

    def __init__(self, _name: str = ""):
        self._key = ""

    def load(self) -> str:
        return self._key

    def save(self, key: str) -> None:
        self._key = key

    def delete(self) -> None:
        self._key = ""


if os.name == "nt":
    from ctypes import wintypes

    class _Credential(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.c_void_p), ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    _GENERIC, _THIS_PC, _NOT_FOUND = 1, 2, 1168
    _api = ctypes.WinDLL("advapi32", use_last_error=True)
    _api.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
    _api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                               ctypes.POINTER(ctypes.POINTER(_Credential))]
    _api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _api.CredFree.argtypes, _api.CredFree.restype = [ctypes.c_void_p], None
    for _call in (_api.CredWriteW, _api.CredReadW, _api.CredDeleteW):
        _call.restype = wintypes.BOOL

    class WindowsKeys:
        """Keeps the key in Windows Credential Manager. Any of these can raise OSError."""

        remembers = True

        def __init__(self, name: str):
            self.name = name

        def load(self) -> str:
            found = ctypes.POINTER(_Credential)()
            if not _api.CredReadW(self.name, _GENERIC, 0, ctypes.byref(found)):
                if ctypes.get_last_error() == _NOT_FOUND:
                    return ""
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                return ctypes.string_at(found.contents.CredentialBlob, found.contents.CredentialBlobSize).decode("utf-8", "replace")
            finally:
                _api.CredFree(found)

        def save(self, key: str) -> None:
            secret = key.encode("utf-8")
            blob = ctypes.create_string_buffer(secret, len(secret))
            entry = _Credential(Type=_GENERIC, TargetName=self.name, CredentialBlobSize=len(secret),
                                CredentialBlob=ctypes.cast(blob, ctypes.c_void_p), Persist=_THIS_PC, UserName="VitaForge")
            if not _api.CredWriteW(ctypes.byref(entry), 0):
                raise ctypes.WinError(ctypes.get_last_error())

        def delete(self) -> None:
            if not _api.CredDeleteW(self.name, _GENERIC, 0) and ctypes.get_last_error() != _NOT_FOUND:
                raise ctypes.WinError(ctypes.get_last_error())


def for_this_pc(name: str):
    return WindowsKeys(name) if os.name == "nt" else SessionKeys(name)
