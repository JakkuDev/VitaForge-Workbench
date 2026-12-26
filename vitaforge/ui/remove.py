"""The window that asks before a project is taken off the list, with or without its files."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path

from ..core.projects import describe_error
from ..core.removal import Removal
from . import theme as T
from .widgets import make_button, show_dialog

KEEP, DELETE = "Remove from list", "Remove and delete files"


def _some(names: tuple[str, ...], most: int = 4) -> str:
    more = len(names) - most
    return ", ".join(names[:most]) + (f" and {more} more" if more > 0 else "")


class RemoveDialog:
    """`removal` is what can go to the Recycle Bin, or None with `no_files` saying why nothing can. `remove_files` is
    called away from the window with its handle, then `forget` with whether the files went. After a problem `refresh` is
    called instead, because some of the files may have gone."""

    def __init__(self, root: tk.Misc, name: str, folder: Path, removal: Removal | None, no_files: str, game: Path | None,
                 remove_files, forget, refresh):
        self.remove_files, self.forget, self.refresh = remove_files, forget, refresh
        self.window = tk.Toplevel(root, bg=T.PANEL)
        self.window.withdraw()
        self.window.title("Remove project")
        self.window.transient(root)
        self.window.resizable(False, False)
        body = tk.Frame(self.window, bg=T.PANEL)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        self._label(body, f"Remove {name}?", T.FONT_SECTION).pack(fill="x")
        self._label(body, str(folder), T.FONT_SMALL, T.MUTED).pack(fill="x", pady=(2, 0))
        self._label(body, "This takes the project off your list in VitaForge." + (
            " Unless you tick the box, its files stay where they are and Open project brings it back." if removal else "")
        ).pack(fill="x", pady=(10, 0))
        self.with_files = tk.BooleanVar(self.window, False)
        self.box = None
        if removal:
            self.box = tk.Checkbutton(
                body, text="Also move its files to the Recycle Bin", variable=self.with_files, command=self._ticked,
                font=T.FONT_BOLD, bg=T.PANEL, fg=T.TEXT, activebackground=T.PANEL, activeforeground=T.TEXT,
                selectcolor=T.WELL, anchor="w", bd=0, highlightthickness=1, highlightbackground=T.PANEL,
                highlightcolor=T.TEXT, cursor="hand2")
            self.box.pack(fill="x", pady=(14, 2))
            if removal.whole_folder:
                what = "The whole project folder goes, with its results, built packages, build files, AI changes and AI chats."
            else:
                what = (f"What VitaForge made goes: {_some(removal.going)}. The folder stays, because it also holds "
                        f"{_some(removal.staying)}.")
            if game:
                what += f" The game's own files are not touched: {game}"
            self._label(body, what, colour=T.WARNING).pack(fill="x")
        elif no_files:
            self._label(body, no_files, colour=T.WARNING).pack(fill="x", pady=(10, 0))
        self.problem = self._label(body, "", colour=T.BLOCKER)
        self.problem.pack(fill="x", pady=(8, 0))
        foot = tk.Frame(body, bg=T.PANEL)
        foot.pack(fill="x", pady=(6, 0))
        self.confirm = make_button(foot, KEEP, self._confirm, kind="primary")
        self.confirm.pack(side="right")
        self.cancel = make_button(foot, "Cancel", self.close)
        self.cancel.pack(side="right", padx=(0, 8))
        self.moving = False
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _event: self.close())
        show_dialog(self.window, root)
        self.window.grab_set()
        self.cancel.focus_set()

    @staticmethod
    def _label(parent, text, font=T.FONT, colour=T.TEXT) -> tk.Label:
        return tk.Label(parent, text=text, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w", wraplength=560)

    def _ticked(self) -> None:
        self.confirm.configure(text=DELETE if self.with_files.get() else KEEP)

    def close(self) -> None:
        if not self.moving:
            self.window.destroy()

    def _confirm(self) -> None:
        if self.moving:
            return
        if not self.with_files.get():
            self.window.destroy()
            self.forget(False)
            return
        self._set_moving(True)
        self.problem.configure(text="Moving the files to the Recycle Bin…", fg=T.MUTED)
        handle = int(self.window.wm_frame(), 16)
        done: queue.SimpleQueue = queue.SimpleQueue()
        remove_files = self.remove_files

        def work():
            try:
                remove_files(handle)
                done.put("")
            except Exception as exc:  # or the window would wait for ever
                done.put(describe_error(exc))
        # Away from the window, because Windows may show a question of its own over it.
        threading.Thread(target=work, daemon=True).start()
        self.window.after(50, lambda: self._poll(done))

    def _set_moving(self, moving: bool) -> None:
        self.moving = moving
        for widget in (self.confirm, self.cancel, self.box):
            widget.configure(state="disabled" if moving else "normal")

    def _poll(self, done: queue.SimpleQueue) -> None:
        try:
            problem = done.get_nowait()
        except queue.Empty:
            self.window.after(50, lambda: self._poll(done))
            return
        self._set_moving(False)
        if problem:
            self.problem.configure(text=problem, fg=T.BLOCKER)
            self.refresh()
            return
        self.window.destroy()
        self.forget(True)
