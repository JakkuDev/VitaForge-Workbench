"""The window in which the user's AI tries to fix a failed build, and which shows or undoes what an AI changed."""
from __future__ import annotations

import os
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from ..ai.accounts import Accounts
from ..ai.fixer import Fixer, Step
from ..ai.service import Service
from ..core.ai_changes import AiChanges
from ..core.ask_ai import marked_text
from ..core.projects import ProjectError
from . import theme as T
from .ask_ai import ConnectDialog, _Background, _dialog, _money, _show, _store_problem
from .widgets import DarkText, make_button

TRIES = (1, 3, 5)


class FixDialog:
    """`fixer` is None when there is nothing to fix, only changes to look at. `app` starts and stops the builds."""

    def __init__(self, app, accounts: Accounts, changes: AiChanges, fixer: Fixer | None, record: Path | None = None):
        self.app, self.root, self.accounts, self.changes = app, app.root, accounts, changes
        self.fixer, self.record = fixer, record
        self.ai: Service | None = None
        self._job: _Background | None = None
        self._building = self._closing = False
        self.window, self.body = _dialog(self.root, "Let an AI fix it" if fixer else "AI changes")
        self.window.geometry("820x720")
        self.window.minsize(700, 520)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _event: self.close())
        self.body.bind("<Configure>", self._wrap_labels)
        self.tries = tk.IntVar(self.window, 3)
        focus = self._show_start() if fixer else self._show_changes()
        _show(self.window, self.root, focus)

    # ------------------------------------------------------------------ parts every page uses

    def _clear(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()
        self.labels: list[tk.Label] = []

    def _label(self, content: str, font=T.FONT, colour=T.TEXT, space: int = 8, **pack) -> tk.Label:
        width = self.body.winfo_width()
        label = tk.Label(self.body, text=content, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w",
                         wraplength=width - 8 if width > 100 else 760)
        label.pack(fill="x", pady=(0, space), **pack)
        self.labels.append(label)
        return label

    def _wrap_labels(self, event) -> None:
        for label in self.labels:
            label.config(wraplength=max(100, event.width - 8))

    def _foot(self) -> None:
        self.buttons = tk.Frame(self.body, bg=T.PANEL)
        self.buttons.pack(side="bottom", fill="x", pady=(8, 0))
        self.note = self._label("", space=0, side="bottom")
        self.cost = self._label("", T.FONT_SMALL, T.MUTED, 4, side="bottom")

    def _set_buttons(self, *right: tuple, left: tuple = ()) -> tk.Misc:
        """(label, command, kind) from the right edge inwards, and those at the left. Returns the first."""
        for child in self.buttons.winfo_children():
            child.destroy()
        made = []
        for label, command, kind in right:
            made.append(make_button(self.buttons, label, command, kind=kind))
            made[-1].pack(side="right", padx=(8, 0))
        for label, command in left:
            make_button(self.buttons, label, command, kind="ghost").pack(side="left")
        return made[0]

    def _box(self) -> DarkText:
        box = DarkText(self.body, bg=T.BG, fg=T.TEXT, insertbackground=T.TEXT, wrap="word", relief="flat", bd=0,
                       highlightthickness=0, padx=12, pady=10, font=T.FONT, state="disabled")
        box.pack(fill="both", expand=True, pady=(0, 10))
        for tag, options in (("who", {"font": T.FONT_BOLD, "foreground": T.ACCENT, "spacing1": 10, "spacing3": 2}),
                             ("news", {"foreground": T.MUTED}), ("good", {"foreground": T.SUCCESS, "font": T.FONT_BOLD}),
                             ("bad", {"foreground": T.BLOCKER}),
                             ("code", {"font": T.FONT_MONO, "foreground": T.MUTED}),
                             ("+", {"font": T.FONT_MONO, "foreground": T.SUCCESS}),
                             ("-", {"font": T.FONT_MONO, "foreground": T.BLOCKER}),
                             ("file", {"font": T.FONT_BOLD, "spacing1": 6})):
            box.tag_configure(tag, **options)
        return box

    @staticmethod
    def _write(box: tk.Text, text: str, tag: str = "") -> None:
        box.config(state="normal")
        box.insert("end-1c", marked_text(text) + "\n", tag)
        box.config(state="disabled")

    def _write_diff(self, box: tk.Text, diff: str) -> None:
        lines = diff.split("\n")
        for before, line in zip(["", *lines], lines):
            if line.startswith(titles := ("Changed: ", "New file: ", "Build setting: ")):
                self._write(box, line, "file")
            elif not line.startswith("@@"):
                self._write(box, line, line[:1] if line[:1] in ("+", "-") else "code")
            elif not before.startswith(titles):  # some lines in between are not shown
                self._write(box, "…", "code")

    def _tell(self, text: str, colour: str = T.BLOCKER) -> None:
        self.note.config(text=text, fg=colour)

    # ------------------------------------------------------------------ before it starts

    def _show_start(self) -> tk.Misc:
        self._clear()
        try:
            self.ai = self.accounts.in_use()
            problem = ""
        except OSError as exc:
            self.ai, problem = None, _store_problem(exc)
        name = self.ai.name if self.ai else "your AI"
        self._label(f"Let {name} try to fix this", T.FONT_SECTION)
        self._label(f"{name[0].upper() + name[1:]} gets the error and suggests a change to the game's code. VitaForge makes the "
                    "change on a copy, shows it to you and builds again. If the build still fails, it sends the new error and "
                    "tries again. Your game's own files stay as they are, and you can undo everything.")
        self._label("Before you start", T.FONT_BOLD, T.WARNING, 2)
        self._label(f"•  This sends parts of the game's code to {name} exactly as written. Only use it with code you may share.\n"
                    "•  Nobody checks the AI's code. While it is being built it can't open your own files, but VitaForge can't "
                    "promise what the finished game does when you run it.\n"
                    "•  The game's own build scripts run on your PC, so only use source you wrote or trust.", colour=T.WARNING)
        self._foot()
        row = tk.Frame(self.body, bg=T.PANEL)
        row.pack(side="bottom", fill="x", pady=(0, 8))
        tk.Label(row, text="Stop after", font=T.FONT, bg=T.PANEL, fg=T.TEXT).pack(side="left")
        for tries in TRIES:
            tk.Radiobutton(row, text=f"{tries} {'try' if tries == 1 else 'tries'}", variable=self.tries, value=tries,
                           command=self._show_cost, font=T.FONT, bg=T.PANEL, fg=T.TEXT, selectcolor=T.WELL,
                           activebackground=T.PANEL, activeforeground=T.TEXT, highlightthickness=0, bd=0,
                           ).pack(side="left", padx=(12, 0))
        self._label("The first thing it will be sent:", T.FONT_SMALL, T.MUTED, 4)
        box = self._box()
        self._write(box, self.fixer.messages[0]["content"], "code")
        self._tell(problem)
        self._show_cost()
        close = ("Close", self.close, "secondary")
        if self.ai:
            return self._set_buttons((f"Start with {name}", self.start, "primary"), close)
        return self._set_buttons(("Connect your own AI", self.connect, "primary"), close)

    def _show_cost(self) -> None:
        self.cost.config(text=self.fixer.cost_note(self.ai, self.tries.get()) if self.ai else "")

    def connect(self) -> None:
        def changed():
            self._show_start()
            self.app._refresh()
        self.connect_dialog = ConnectDialog(self.window, self.accounts, changed)

    # ------------------------------------------------------------------ while it works

    def start(self) -> None:
        if self._job or self._building:
            return
        self.fixer.start(self.ai, self.tries.get())
        self._clear()
        self.heading = self._label(f"{self.ai.name} is working on it", T.FONT_SECTION)
        self._foot()
        self.log = self._box()
        self._go_on()

    def _go_on(self) -> None:
        self.heading.config(text=f"{self.ai.name} is working on it", fg=T.TEXT)
        self._set_buttons(("Stop", self.stop, "secondary"), left=(("See everything sent", self.show_sent),))
        self._ask()

    def _ask(self) -> None:
        if refused := self.fixer.may_ask(self.ai):
            self._end(refused)
            return
        ai, store, messages = self.ai, self.accounts.store(self.ai), list(self.fixer.messages)
        self.fixer.asked(ai)

        def sending():  # not before: a message that is refused, say for holding the key, is not written down
            self.fixer.sending()
            self._save()
        self._job = _Background(lambda job: ai.ask(store, messages, job.hear, job.stop, sending))
        self.root.after(100, self._poll)

    def _poll(self) -> None:
        job = self._job
        if job is None:
            return
        ended = job.poll()
        if ended is None:
            tries = self.fixer.tries
            self._tell(f"{self.ai.name} is {'writing' if job.text else 'thinking'}… {int(time.monotonic() - job.started)} s   "
                       f"({tries} {'try' if tries == 1 else 'tries'} left)", T.TEXT)
            self.root.after(150, self._poll)
            return
        self._job = None
        answer, problem = ended
        if problem:
            self._end(problem)
            return
        try:
            step = self.fixer.take(answer)
        except (OSError, ProjectError) as exc:
            self._end(f"The change could not be made: {exc}")
            return
        self._save()
        self._take(step)

    def _take(self, step: Step) -> None:
        if step.why:
            self._write(self.log, self.ai.name, "who")
            self._write(self.log, step.why)
        if step.diff:
            self._write_diff(self.log, step.diff)
        if step.news:
            self._write(self.log, step.news, {"fixed": "good", "stop": "bad"}.get(step.next, "news"))
        self.log.see("end")
        self._show_spent()
        if step.next == "ask":
            self._ask()
        elif step.next == "build":
            self._building = True
            self._tell("Starting the build…", T.TEXT)
            if not self.app._start_build(self.app.project, self.changes.source, self._built):
                self._built(None, "", "The build could not be started.")
            else:
                self.root.after(150, self._watch_build)
        elif step.next == "fixed":
            self._end("VitaForge has only built the game, not started it, so nobody knows yet if it works. "
                      + ("Choose Test in emulator to see it run." if self._can_test() else "Test the package before you rely "
                         "on it.") + " The AI's changes stay in your builds until you undo them.", fixed=True)
        else:
            self._end("Not fixed yet. You can let it keep trying, keep the changes and go on later, or undo them."
                      if self.changes else "Not fixed, and nothing was changed.")

    def _show_spent(self, more: str = "") -> None:
        spent = f"Cost so far: {_money(self.fixer.paid)}." if self.fixer.paid else ""
        self.cost.config(text=f"{spent} {more}".strip())

    def _watch_build(self) -> None:
        if self._building and not self._closing:
            self._tell(self.app.status, T.TEXT)
            self.root.after(150, self._watch_build)

    def _built(self, result: dict | None, log: str, problem: str) -> None:
        self._building = False
        if self._closing:
            return
        step = self.fixer.built(result, log, problem)
        self._save()
        self._take(step)

    def _save(self) -> None:
        if self.record:
            try:
                self.fixer.save(self.record)
            except OSError:
                pass  # only a record; "See everything sent" shows the same

    def stop(self) -> None:
        if self._job:
            self._job.stop.set()
            self._job = None
            self._end(f"Stopped. {self.ai.name} may still count what it had done so far.")
        elif self._building:
            self._tell("Stopping the build…", T.TEXT)
            self.app._cancel_inspection()

    # ------------------------------------------------------------------ when it has ended

    def _end(self, words: str, fixed: bool = False) -> None:
        self.heading.config(text="It builds now, but hasn't been tested yet" if fixed else f"{self.ai.name} has stopped",
                            fg=T.SUCCESS if fixed else T.TEXT)
        self._tell(words, T.TEXT)
        right = [("Close", self.close, "secondary")]
        if fixed and self._can_test():
            right.insert(0, ("Test in emulator", self.test, "primary"))
        self._show_spent()
        if not fixed:
            tries = self.tries.get()
            self._show_spent(self.fixer.cost_note(self.ai, tries, more=True))
            right.insert(0, (f"Keep trying ({tries} more)", self.keep_trying, "primary"))
        left = [("See everything sent", self.show_sent)]
        if self.changes:
            right.append(("Undo all changes", self.undo, "secondary"))
            left.append(("See all changes", self.show_all_changes))
        self._set_buttons(*right, left=tuple(left))
        self.app._refresh()

    def _can_test(self) -> bool:
        return os.name == "nt" and "vpk" in self.app.project.artifacts

    def test(self) -> None:
        """On to the emulator test, whose own window says what it does and has the button that starts it."""
        self.close()
        self.app._open_test_dialog()

    def keep_trying(self) -> None:
        self.fixer.start(self.ai, self.tries.get())
        self._show_spent()
        self._go_on()

    def _show_changes(self) -> tk.Misc:
        self._clear()
        self._label("What an AI changed", T.FONT_SECTION)
        self._label("Your builds use these changes. They are on a copy: the game's own files are as they were. Green lines "
                    "were added and red lines were taken out.")
        try:
            moved, diff = self.changes.moved_on(), self.changes.diff()
        except (OSError, ProjectError) as exc:
            moved, diff = [], str(exc)
        if moved:
            self._label(f"You changed {', '.join(moved[:5])} after the AI did. Builds use the AI's version, so your own change "
                        "is not in them. To use yours, undo the AI's changes.", colour=T.WARNING)
        if (self.changes.libraries or self.changes.left_out or self.changes.defines) and not self.changes.fits_draft:
            self._label("The build settings below are not used any more, because the build file is no longer VitaForge's draft.",
                        colour=T.WARNING)
        self._foot()
        self._write_diff(self._box(), diff)
        return self._set_buttons(("Close", self.close, "primary"), ("Undo all changes", self.undo, "secondary"))

    def show_all_changes(self) -> None:
        try:
            diff = self.changes.diff()
        except (OSError, ProjectError) as exc:
            self._tell(str(exc))
            return
        self._show_text("Everything the AI changed", diff, diff=True)

    def show_sent(self) -> None:
        """Word for word, what went to the AI and what came back."""
        self._show_text("Everything sent and received", self.fixer.transcript())

    def _show_text(self, title: str, text: str, diff: bool = False) -> None:
        window, body = _dialog(self.window, title)
        window.geometry("780x640")
        outer, self.body = self.body, body
        make_button(body, "Close", window.destroy).pack(side="bottom", anchor="e")
        box = self._box()
        self.body = outer
        self._write_diff(box, text) if diff else self._write(box, text, "code")
        window.bind("<Escape>", lambda _event: window.destroy())
        window.bind("<Destroy>", lambda event: event.widget is window and self.window.winfo_exists()
                    and self.window.grab_set())
        self.text_window = window
        _show(window, self.window, box)

    def undo(self) -> None:
        if not messagebox.askyesno("Undo all changes", "Undo everything an AI changed in this game? This can't be brought "
                                   "back.\n\nA package that was already built stays until you build again.", parent=self.window):
            return
        try:
            self.changes.undo()
        except (OSError, ProjectError) as exc:
            self._tell(f"The changes could not all be undone. Close any program that has them open, then try again. ({exc})")
            return
        self.app._set_status("The AI's changes are undone. The next build uses the game's own files.")
        self.app._refresh()
        self.close()

    def close(self) -> None:
        self._closing = True
        if self._job:
            self._job.stop.set()
            self._job = None
        if self._building:
            self.app._cancel_inspection()
        self.window.destroy()
        self.app._refresh()
