"""The window that shows the whole prompt for an AI before anything is copied."""
from __future__ import annotations

import tkinter as tk

from . import theme as T
from .widgets import DarkText, show_dialog


class AskAiDialog:
    """Shows the prompt and copies exactly what the box holds. It has no connection to any AI."""

    def __init__(self, root: tk.Tk, prompt: str, make_button, set_status):
        self.root, self.set_status = root, set_status
        self.window = tk.Toplevel(root, bg=T.PANEL)
        self.window.withdraw()
        self.window.title("Copy for AI")
        self.window.transient(root)
        self.window.geometry("800x680")
        self.window.minsize(560, 420)
        body = tk.Frame(self.window, bg=T.PANEL)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        self.labels = []
        for content, font, colour in (
            ("Copy a question about this problem", T.FONT_SECTION, T.TEXT),
            ("This is everything that will be copied, and you can change or delete any of it here. Paste it into "
             "any AI you use. VitaForge sends nothing itself.", T.FONT, T.TEXT),
            ("VitaForge takes out user names, folders and email addresses it recognises, but it can miss some. "
             "The text can include a few lines of the game's code or messages. Read it before you paste it.",
             T.FONT, T.WARNING),
        ):
            label = tk.Label(body, text=content, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w",
                             wraplength=740)
            label.pack(fill="x", pady=(0, 8))
            self.labels.append(label)
        body.bind("<Configure>", self._wrap_labels)

        # Packed before the text, so that a small window shrinks the text and not the buttons.
        buttons = tk.Frame(body, bg=T.PANEL)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        self.copy_button = make_button(buttons, "Copy text", self.copy, kind="primary")
        self.copy_button.pack(side="right")
        make_button(buttons, "Close", self.window.destroy).pack(side="right", padx=(0, 8))
        self.note = tk.Label(buttons, text="", font=T.FONT, bg=T.PANEL, fg=T.SUCCESS, anchor="w")
        self.note.pack(side="left", fill="x", expand=True)

        self.text = DarkText(body, bg=T.BG, fg=T.TEXT, insertbackground=T.TEXT, font=T.FONT_MONO, wrap="word",
                             relief="flat", bd=0, highlightthickness=0, padx=12, pady=10, undo=True)
        self.text.pack(fill="both", expand=True)
        self.text.insert("1.0", prompt)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self.text.bind("<<Modified>>", self._changed)
        self.window.bind("<Escape>", lambda _event: self.window.destroy())
        show_dialog(self.window, root)
        self.window.grab_set()
        self.text.focus_set()

    def _wrap_labels(self, event) -> None:
        for label in self.labels:
            label.config(wraplength=max(100, event.width - 8))

    def _changed(self, _event=None) -> None:
        if self.text.edit_modified():
            self.note.config(text="")  # what was copied is no longer what the box shows
            self.text.edit_modified(False)

    def copy(self) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.text.get("1.0", "end-1c"))
        except tk.TclError as exc:
            self.note.config(text=f"Could not copy: {exc}", fg=T.BLOCKER)
            return
        self.note.config(text="Copied. Now paste it into your AI.", fg=T.SUCCESS)
        self.set_status("Copied the question for an AI. VitaForge sent nothing.")
