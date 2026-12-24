"""Find, start and drive Vita3K on Windows.

Input is posted to the game window only, and screenshots use PrintWindow, so other applications
keep focus. Only the process started here is addressed, and a job object closes it if this
process is killed.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import struct
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from ..core.emulator import BUTTONS, awake_clock  # also puts the vendored porter on the import path
from ..core.projects import ProjectError, atomic_write_text
from vita_porter import sfo

SETTINGS_NAME = "emulator.json"
MAX_LOG_BYTES = 4 * 1024 * 1024
# How Vita3K 4725 logs an install: a line for each file before it unpacks it, or why it gave up.
_EXTRACTING = re.compile(r"(\[[\d:.]+\] \|I\| \[install_archive_content\]: Extracting ([^\r\n]+))")
_FAILED = re.compile(r"(?m)^\[[\d:.]+\] \|[EC]\| \[([^\]\r\n]+)\]: ((?:Failed to (?:extract|create|remove|load archive)|"
                     r"miniz error|A Vitamin dump|Install app before patch|param\.sfo has no title ID|"
                     r"[^\r\n]*(?:is not a readable param\.sfo|could not be decrypted))[^\r\n]*)")
_INSTALLERS = {"install_archive_content", "install_archive", "set_content_path", "get_archive_contents_path"}
# Vita3K key names (as in config.yml) -> (virtual key, extended).
_NAMED_KEYS = {
    "Enter": (0x0D, False), "Space": (0x20, False), "Tab": (0x09, False), "Backspace": (0x08, False),
    "Escape": (0x1B, False), "ShiftLeft": (0xA0, False), "ShiftRight": (0xA1, False),
    "ControlLeft": (0xA2, False), "ControlRight": (0xA3, True),
    "ArrowLeft": (0x25, True), "ArrowUp": (0x26, True), "ArrowRight": (0x27, True), "ArrowDown": (0x28, True),
}


def virtual_key(name: str) -> tuple[int, bool] | None:
    if name in _NAMED_KEYS:
        return _NAMED_KEYS[name]
    if len(name) == 4 and name.startswith("Key") and "A" <= name[3] <= "Z":
        return ord(name[3]), False
    if len(name) == 6 and name.startswith("Digit") and name[5].isdigit():
        return ord(name[5]), False
    return None


def saved_emulator(config_dir: Path) -> str | None:
    try:
        value = json.loads((config_dir / SETTINGS_NAME).read_text(encoding="utf-8")).get("vita3k")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def save_emulator(config_dir: Path, path: str) -> None:
    atomic_write_text(config_dir / SETTINGS_NAME, json.dumps({"vita3k": str(path)}) + "\n")


def find_vita3k(config_dir: Path) -> Path | None:
    candidates = [os.environ.get("VITAFORGE_VITA3K"), saved_emulator(config_dir), r"C:\Vita3K\Vita3K.exe"]
    for variable in ("LOCALAPPDATA", "ProgramFiles"):
        if os.environ.get(variable):
            candidates.append(os.path.join(os.environ[variable], "Vita3K", "Vita3K.exe"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


def read_config(exe: Path) -> dict:
    """The flat `name: value` lines of the config.yml beside the emulator."""
    values = {}
    try:
        text = (exe.parent / "config.yml").read_text(encoding="utf-8", errors="replace")[:1 << 20]
    except OSError:
        return values
    for line in text.splitlines():
        if line[:1].isalpha() and ": " in line:
            name, value = line.split(": ", 1)
            values[name] = value.strip().strip("\"'")
    return values


def log_stamp(exe: Path) -> tuple[int, int] | None:
    """Identifies the current vita3k.log, to tell it from the one a new run writes."""
    try:
        found = (exe.parent / "vita3k.log").stat()
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


def installed_copy(exe: Path, title_id: str) -> tuple[bool | None, str]:
    """Whether Vita3K already has this title installed (None: it cannot be told), and its name."""
    preference = read_config(exe).get("pref-path")
    if not preference or not Path(preference).is_dir():
        return None, ""
    folder = Path(preference) / "ux0" / "app" / title_id
    try:
        if not folder.is_dir():
            return False, ""
        data = (folder / "sce_sys" / "param.sfo").read_bytes()[:1 << 20]
        return True, str(sfo.parse(data).get("TITLE", ""))[:128]
    except (OSError, ValueError, struct.error):
        return True, ""


def key_map(config: dict) -> dict:
    keys = {}
    for button, setting in BUTTONS.items():
        key = virtual_key(config.get(setting, ""))
        if key:
            keys[button] = key
    return keys


class _Api:
    """ctypes signatures, loaded only on Windows."""

    def __init__(self):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u, g, k = self.user32, self.gdi32, self.kernel32
        self.EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        signatures = [
            (u.EnumWindows, wintypes.BOOL, [self.EnumProc, wintypes.LPARAM]),
            (u.IsWindowVisible, wintypes.BOOL, [wintypes.HWND]),
            (u.IsHungAppWindow, wintypes.BOOL, [wintypes.HWND]),
            (u.GetWindowThreadProcessId, wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
            (u.GetWindowTextW, ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
            (u.GetClientRect, wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]),
            (u.PostMessageW, wintypes.BOOL, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
            (u.MapVirtualKeyW, wintypes.UINT, [wintypes.UINT, wintypes.UINT]),
            (u.PrintWindow, wintypes.BOOL, [wintypes.HWND, wintypes.HDC, wintypes.UINT]),
            (u.GetDC, wintypes.HDC, [wintypes.HWND]),
            (u.ReleaseDC, ctypes.c_int, [wintypes.HWND, wintypes.HDC]),
            (g.CreateCompatibleDC, wintypes.HDC, [wintypes.HDC]),
            (g.CreateCompatibleBitmap, wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]),
            (g.SelectObject, wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]),
            (g.DeleteObject, wintypes.BOOL, [wintypes.HGDIOBJ]),
            (g.DeleteDC, wintypes.BOOL, [wintypes.HDC]),
            (g.GetDIBits, ctypes.c_int, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                         ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]),
            (k.CreateJobObjectW, wintypes.HANDLE, [ctypes.c_void_p, wintypes.LPCWSTR]),
            (k.SetInformationJobObject, wintypes.BOOL,
             [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]),
            (k.AssignProcessToJobObject, wintypes.BOOL, [wintypes.HANDLE, wintypes.HANDLE]),
            (k.GetProcessIoCounters, wintypes.BOOL, [wintypes.HANDLE, ctypes.c_void_p]),
        ]
        for function, result, arguments in signatures:
            function.restype, function.argtypes = result, arguments


class _BitmapHeader(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                ("image_size", wintypes.DWORD), ("x_ppm", wintypes.LONG), ("y_ppm", wintypes.LONG),
                ("used", wintypes.DWORD), ("important", wintypes.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in ("r", "w", "o", "rb", "wb", "ob")]


class _BasicLimits(ctypes.Structure):
    _fields_ = [("per_process_time", ctypes.c_longlong), ("per_job_time", ctypes.c_longlong),
                ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
                ("max_working_set", ctypes.c_size_t), ("active_processes", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", _IoCounters), ("process_memory", ctypes.c_size_t),
                ("job_memory", ctypes.c_size_t), ("peak_process_memory", ctypes.c_size_t),
                ("peak_job_memory", ctypes.c_size_t)]


def _last_extracting(log: str) -> re.Match | None:
    """The newest "Extracting" line, found from the end: the log holds one for every file."""
    at = log.rfind("[install_archive_content]: Extracting ")
    return _EXTRACTING.match(log, log.rfind("\n", 0, at) + 1) if at >= 0 else None


def already_running() -> bool:
    listing = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Vita3K.exe", "/NH", "/FO", "CSV"], capture_output=True,
        stdin=subprocess.DEVNULL,  # a program started with the worker's own input would wait on the app
        text=True, errors="replace", timeout=30, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return '"vita3k.exe"' in listing.stdout.lower()


class Vita3KSession:
    def __init__(self, exe: Path, vpk: Path, title_id: str):
        if os.name != "nt":
            raise ProjectError("Emulator testing needs Windows.")
        self.exe, self.title_id = exe, title_id
        self.stopping = lambda: False
        self.keys = key_map(read_config(exe))
        if already_running():
            raise ProjectError("Vita3K is already running. Close it, then start the test again.")
        self.api = _Api()
        self.api.user32.SetProcessDPIAware()
        self.started_at = time.time()
        self.previous_log = log_stamp(exe)
        # -w: do not rewrite the user's config.yml.
        self.process = subprocess.Popen(
            [str(exe), "-w", str(vpk)], cwd=exe.parent, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self._job = self._tie_to_this_process()

    def _tie_to_this_process(self):
        kernel = self.api.kernel32
        job = kernel.CreateJobObjectW(None, None)
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not (job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
                and kernel.AssignProcessToJobObject(job, wintypes.HANDLE(int(self.process._handle)))):
            self.process.kill()
            raise ProjectError("Could not set up safe cancellation, so Vita3K was not left running.")
        return job

    def _windows(self) -> list[tuple[int, str]]:
        found = []

        def visit(handle, _):
            pid = wintypes.DWORD()
            self.api.user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            if pid.value == self.process.pid and self.api.user32.IsWindowVisible(handle):
                title = ctypes.create_unicode_buffer(256)
                self.api.user32.GetWindowTextW(handle, title, 256)
                found.append((handle, title.value))
            return True

        self.api.user32.EnumWindows(self.api.EnumProc(visit), 0)
        return found

    def _game_window(self):
        # Vita3K titles the running game "<name> (<TITLEID>) | <renderer> | ...".
        for handle, title in self._windows():
            if f"({self.title_id}) |" in title:
                return handle
        return None

    def running(self) -> bool:
        return self.process.poll() is None

    def game_ready(self) -> bool:
        return self._game_window() is not None

    def install_finished(self) -> bool:
        return "installed successfully" in self.log_text()

    def install_activity(self) -> tuple[int, int]:
        """Changes while Vita3K is working on an install: its log grows, or it reads and writes files. The log
        alone is not enough, since nothing is logged while one large file is unpacked."""
        counters = _IoCounters()
        moved = 0
        if self.api.kernel32.GetProcessIoCounters(wintypes.HANDLE(int(self.process._handle)),
                                                  ctypes.byref(counters)):
            moved = counters.rb + counters.wb
        stamp = log_stamp(self.exe)
        return (stamp[1] if stamp else 0), moved >> 20  # whole MiB, so that idle chatter does not count

    def install_progress(self) -> tuple[str, int]:
        """Changes only when the install gets somewhere: Vita3K starts another file, or the one it is
        unpacking grows."""
        found = _last_extracting(self.log_text())
        if not found:
            return "", 0
        line, path = found.groups()
        try:
            return line, os.stat(path).st_size  # asks the file itself; a folder listing can lag behind
        except OSError:
            return line, -1

    def install_failure(self) -> str | None:
        """What Vita3K said, if the last thing it did about the install was to give up on it."""
        log = self.log_text()
        if "installed successfully" in log:
            return None
        last = _last_extracting(log)
        started = last.end() if last else 0
        own = re.compile(rf"ux0[/\\]app[/\\]{self.title_id}")
        for found in _FAILED.finditer(log, started):
            function, message = found.group(1), found.group(2)
            if function in _INSTALLERS or own.search(message):
                return message[:240]
        return None

    def hung(self) -> bool:
        handle = self._game_window()
        return bool(handle and self.api.user32.IsHungAppWindow(handle))

    def close_prompts(self) -> None:
        for handle, title in self._windows():
            if title == "Update Available":
                self.api.user32.PostMessageW(handle, 0x0010, 0, 0)

    def press(self, button: str, seconds: float) -> None:
        if button not in self.keys:
            raise ProjectError(f"Vita3K has no usable keyboard binding for '{button}'.")
        key, extended = self.keys[button]
        handle = self._game_window()
        if not handle:
            return
        down = 1 | (self.api.user32.MapVirtualKeyW(key, 0) << 16) | ((1 << 24) if extended else 0)
        self.api.user32.PostMessageW(handle, 0x0100, key, down)
        try:
            until = time.monotonic() + seconds
            while time.monotonic() < until and not self.stopping():
                time.sleep(max(0.0, min(0.1, until - time.monotonic())))
        finally:
            self.api.user32.PostMessageW(handle, 0x0101, key, down | 0xC0000000)
        time.sleep(0.35)

    def capture(self) -> tuple[int, int, bytes]:
        handle = self._game_window()
        rect = wintypes.RECT()
        if not handle or not self.api.user32.GetClientRect(handle, ctypes.byref(rect)):
            raise ProjectError("The game window closed while a screenshot was being taken.")
        width, height = rect.right, rect.bottom
        if not (0 < width <= 8192 and 0 < height <= 8192):
            raise ProjectError("The game window is minimised, so it cannot be captured.")
        user, gdi = self.api.user32, self.api.gdi32
        screen = user.GetDC(None)
        memory = gdi.CreateCompatibleDC(screen)
        bitmap = gdi.CreateCompatibleBitmap(screen, width, height)
        previous = gdi.SelectObject(memory, bitmap)
        try:
            # PW_CLIENTONLY | PW_RENDERFULLCONTENT: works when the window is covered.
            drawn = user.PrintWindow(handle, memory, 3)
            header = _BitmapHeader(ctypes.sizeof(_BitmapHeader), width, -height, 1, 32)
            pixels = ctypes.create_string_buffer(width * height * 4)
            gdi.SelectObject(memory, previous)
            lines = gdi.GetDIBits(memory, bitmap, 0, height, pixels, ctypes.byref(header), 0)
            if not drawn or lines != height:
                raise ProjectError("Windows could not capture the game window.")
        finally:
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(memory)
            user.ReleaseDC(None, screen)
        raw = pixels.raw
        rgb = bytearray(width * height * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = raw[2::4], raw[1::4], raw[0::4]
        return width, height, bytes(rgb)

    def close(self, limit: float = 20, again: float = 2) -> None:
        if self.process.poll() is not None:
            return
        clock = awake_clock(time.monotonic)  # a PC that sleeps here has not used up Vita3K's time to close
        until = clock() + limit
        while clock() < until:
            # Asked again until it goes: a request made while a game is starting can be ignored.
            for handle, _ in self._windows():
                self.api.user32.PostMessageW(handle, 0x0010, 0, 0)
            try:
                self.process.wait(again)
                return
            except subprocess.TimeoutExpired:
                pass
        self.process.kill()
        self.process.wait(10)

    def log_text(self) -> str:
        path = self.exe.parent / "vita3k.log"
        try:
            if path.stat().st_mtime < self.started_at - 2 or log_stamp(self.exe) == self.previous_log:
                return ""
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - MAX_LOG_BYTES))
                head = b""
                if stream.tell():
                    # Keep the start of a long log, which holds the version line.
                    position = stream.tell()
                    stream.seek(0)
                    head = stream.read(4096) + b"\n...\n"
                    stream.seek(position)
                return (head + stream.read(MAX_LOG_BYTES)).decode("utf-8", errors="replace")
        except OSError:
            return ""
