"""The window that connects the user's own AI, and what every window that asks one needs."""
from __future__ import annotations

import queue
import re
import threading
import time
import tkinter as tk
import webbrowser

from ..ai.accounts import CHATGPT, CLAUDE, DEEPSEEK, OPENAI, Accounts
from ..ai.service import AiError, Service, Stopped
from . import theme as T
from .widgets import DarkText, make_button, show_dialog


class _Background:
    """One call to the AI, away from the window so that it stays usable. Only the queue passes between them."""

    def __init__(self, work):
        self.stop, self.started = threading.Event(), time.monotonic()
        self.text = ""  # the answer so far
        self._done: queue.SimpleQueue = queue.SimpleQueue()
        threading.Thread(target=self._run, args=(work,), daemon=True).start()

    def _run(self, work) -> None:
        try:
            self._done.put((work(self), None))
        except Stopped:
            pass
        except AiError as exc:
            self._done.put((None, str(exc)))
        except OSError as exc:
            self._done.put((None, _store_problem(exc)))
        except Exception as exc:  # or the window would wait for ever
            self._done.put((None, f"Something unexpected went wrong ({type(exc).__name__})."))

    def hear(self, text: str) -> None:
        self.text = text

    def poll(self) -> tuple | None:
        """(result, None) or (None, what went wrong) once it has ended."""
        try:
            return self._done.get_nowait()
        except queue.Empty:
            return None


def _dialog(parent: tk.Misc, title: str) -> tuple[tk.Toplevel, tk.Frame]:
    window = tk.Toplevel(parent, bg=T.PANEL)
    window.withdraw()
    window.title(title)
    window.transient(parent)
    body = tk.Frame(window, bg=T.PANEL)
    body.pack(fill="both", expand=True, padx=18, pady=16)
    return window, body


def _show(window: tk.Toplevel, parent: tk.Misc, focus: tk.Misc) -> None:
    show_dialog(window, parent)
    window.grab_set()
    focus.focus_set()


def _store_problem(exc: OSError) -> str:
    return f"Windows could not open or save your key: {exc.strerror or exc}"


def _money(dollars: float) -> str:
    return "less than 1 cent" if dollars < .01 else f"about {round(dollars * 100)} cent{'s' if dollars >= .015 else ''}"


class ConnectDialog:
    """Chooses which AI answers, and adds or removes the user's own accounts."""

    def __init__(self, parent: tk.Misc, accounts: Accounts, on_change):
        self.parent, self.accounts, self.on_change = parent, accounts, on_change
        self.root = parent._root()
        self._job: _Background | None = None
        self.window, self.body = _dialog(parent, "Connect your own AI")
        self.window.resizable(False, False)
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        problem = ""
        try:
            current = accounts.in_use()
        except OSError as exc:
            current, problem = None, _store_problem(exc)
        focus = self._fill_connected(current) if current else self._fill_choices()
        self.note.config(text=problem)
        _show(self.window, parent, focus)

    def _label(self, content: str, font=T.FONT, colour=T.TEXT, space: int = 10, parent: tk.Misc | None = None) -> tk.Label:
        label = tk.Label(parent or self.body, text=content, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w",
                         wraplength=560)
        label.pack(fill="x", pady=(0, space))
        return label

    def _buttons(self) -> tk.Frame:
        self.note = self._label("", colour=T.BLOCKER)
        row = tk.Frame(self.body, bg=T.PANEL)
        row.pack(fill="x")
        return row

    def _page(self, fill, *arguments) -> None:
        """Swap what the window shows."""
        self._job = None
        for child in self.body.winfo_children():
            child.destroy()
        fill(*arguments).focus_set()

    # ------------------------------------------------------------------ the pages

    def _fill_choices(self) -> tk.Misc:
        self._label("Which AI do you use?", T.FONT_SECTION)
        self._label("VitaForge can ask it for help with your game and show you the answer. Nothing is sent until you press "
                    "a button that sends it.")
        self.choices = {}
        for services, about in (
                ((CHATGPT, OPENAI), "Sign in with a ChatGPT Plus or Pro plan. Or use an OpenAI key, which you pay for "
                                    "separately."),
                ((CLAUDE,), "Needs a Claude API key, which you pay for separately. Anthropic does not let other apps use a "
                            "Claude plan such as Pro or Max."),
                ((DEEPSEEK,), "Needs a DeepSeek key, which you pay for by the question. The cheapest of the three.")):
            row = tk.Frame(self.body, bg=T.PANEL)
            row.pack(fill="x", pady=(4, 10))
            name = self._label(services[0].name, T.FONT_BOLD, space=2, parent=row)
            self._label(about, T.FONT_SMALL, T.MUTED, 6, row)
            if CHATGPT in services:  # OpenAI asks for this before anyone signs in
                self._label(self._sign_in_privacy(), T.FONT_SMALL, T.MUTED, 6, row)
            buttons = tk.Frame(row, bg=T.PANEL)
            buttons.pack(fill="x")
            for service in services:
                try:
                    connected = self.accounts.is_connected(service)
                except OSError:
                    connected = False
                if connected:
                    name.config(text=f"{services[0].name}  ·  connected", fg=T.SUCCESS)
                label = (f"Use {service.name}" if connected else "Continue with ChatGPT" if service.signs_in else
                         "Use an OpenAI key" if service is OPENAI else f"Connect {service.name}")
                self.choices[service.id] = button = make_button(buttons, label, lambda service=service: self.choose(service))
                button.pack(side="left", padx=(0, 8))
        self._label("No key or plan? Close this, open AI chat, then choose Copy question. You can paste the question into the free "
                    "version of any AI.", T.FONT_SMALL, T.MUTED, 6)
        row = self._buttons()
        make_button(row, "Close", self.close).pack(side="right")
        return self.choices[CHATGPT.id]

    def _fill_key_form(self, service: Service) -> tk.Misc:
        self._label(f"Connect {service.name} with a key", T.FONT_SECTION)
        self._label(f"1.  Make a key on {service.website}, and add a little credit there. A question usually costs "
                    f"{service.usual_cost}.", space=0)
        make_button(self.body, f"Open {service.company}'s key page", lambda: webbrowser.open(service.key_page),
                    kind="ghost").pack(anchor="w")
        self._label("2.  Paste the key here.", space=6)
        self.entry = tk.Entry(self.body, show="•", bg=T.WELL, fg=T.TEXT, insertbackground=T.TEXT, font=T.FONT_MONO,
                              relief="flat", highlightthickness=1, highlightbackground=T.BORDER, highlightcolor=T.ACCENT)
        self.entry.pack(fill="x", ipady=7, pady=(0, 10))
        self.entry.bind("<Return>", lambda _event: self.connect(service))
        self._about_keeping(service, "key")
        row = self._buttons()
        self.connect_button = make_button(row, "Connect", lambda: self.connect(service), kind="primary")
        self.connect_button.pack(side="right")
        make_button(row, "Back", lambda: self._page(self._fill_choices)).pack(side="right", padx=(0, 8))
        return self.entry

    def _fill_sign_in(self, service: Service) -> tk.Misc:
        self._label(f"Finish signing in to {service.name}", T.FONT_SECTION)
        self._label("Your browser has opened OpenAI's own page. Sign in there, and allow VitaForge to use your plan. Then "
                    "come back here. VitaForge never sees your password.")
        self._label("It needs ChatGPT Plus or Pro. Questions count towards your plan, and you can set a limit for VitaForge "
                    "in ChatGPT's settings.")
        self._about_keeping(service, "sign-in")
        row = self._buttons()
        self.connect_button = make_button(row, "Try again", lambda: self.connect(service), kind="primary")
        self.connect_button.pack(side="right")
        back = make_button(row, "Back", self.back)
        back.pack(side="right", padx=(0, 8))
        return back

    def _sign_in_privacy(self) -> str:
        kept = ("They are kept on this PC only, in Windows Credential Manager. Sign out removes all but the id."
                if self.accounts.remembers else "VitaForge forgets them when you close it.")
        return ("Privacy: if you sign in, OpenAI gives VitaForge your ChatGPT account's email address, its id and a sign-in "
                f"code. {kept} VitaForge uses them only to show who is signed in and to ask your questions. They go to "
                "nobody but OpenAI, which also gets every question you send.")

    def _about_keeping(self, service: Service, what: str) -> None:
        self._label(f"Windows keeps the {what} encrypted for your account, in its Credential Manager. It is never put in "
                    "your projects or reports." if self.accounts.remembers else
                    f"VitaForge forgets the {what} when you close it, because this system has no safe place it can rely on.",
                    T.FONT_SMALL, T.MUTED)
        self._label(f"{service.notice} Treat a question you send like anything else you post online.", T.FONT_SMALL,
                    T.WARNING, 6)

    def _fill_connected(self, service: Service, news: str = "") -> tk.Misc:
        self._label(f"{service.name} is connected", T.FONT_SECTION)
        if news:
            self._label(news, colour=T.SUCCESS)
        if service.signs_in:
            self._label("You're using your ChatGPT plan. Questions count towards it, and you can see or limit that in "
                        "ChatGPT's settings.")
        self._label("When a build or test fails, choose Ask an AI. You see the question before it is sent, and "
                    "nothing is sent by itself.")
        if not service.signs_in:
            self._label("Removing the key takes it off this PC. To stop it working anywhere, delete it on "
                        f"{service.website} too.", T.FONT_SMALL, T.MUTED, 6)
        row = self._buttons()
        done = make_button(row, "Done", self.close, kind="primary")
        done.pack(side="right")
        self.remove_button = make_button(row, "Sign out" if service.signs_in else "Remove key", lambda: self.remove(service))
        self.remove_button.pack(side="right", padx=(0, 8))
        self.other_button = make_button(row, "Use another AI", lambda: self._page(self._fill_choices), kind="ghost")
        self.other_button.pack(side="left")
        if service.usage_page:
            make_button(row, "Manage usage", lambda: webbrowser.open(service.usage_page), kind="ghost").pack(side="left")
        return done

    # ------------------------------------------------------------------ what the buttons do

    def _tell(self, text: str, colour: str = T.BLOCKER) -> None:
        self.note.config(text=text, fg=colour)

    def choose(self, service: Service) -> None:
        try:
            if self.accounts.is_connected(service):
                self.accounts.use(service)
                self._page(self._fill_connected, service)
                self.on_change()
                return
        except OSError as exc:
            self._tell(_store_problem(exc))
            return
        if service.signs_in:
            self._page(self._fill_sign_in, service)
            self.connect(service)
        else:
            self._page(self._fill_key_form, service)

    def connect(self, service: Service) -> None:
        if self._job:
            return
        pasted, store = "" if service.signs_in else self.entry.get(), self.accounts.store(service)
        self.connect_button.state(["disabled"])
        self._tell("Waiting for your browser…" if service.signs_in else
                   f"Checking the key with {service.company}, which is free…", T.TEXT)
        self._start(lambda job: service.connect(pasted, store, job.stop), lambda found: self._connected(service, *found))

    def _connected(self, service: Service, credential: str, news: str) -> None:
        try:
            self.accounts.connect(service, credential)
        except OSError as exc:
            self._failed(_store_problem(exc))
            return
        self._page(self._fill_connected, service, news)
        self.on_change()

    def _failed(self, problem: str) -> None:
        self._tell(problem)
        for button in (self.connect_button, self.remove_button):
            if button is not None and button.winfo_exists():
                button.state(["!disabled"])

    connect_button = remove_button = None

    def _start(self, work, then) -> None:
        # Timers belong to the main window, which outlives this one.
        self._job = _Background(work)
        self.root.after(80, self._poll, self._job, then)

    def _poll(self, job: _Background, then) -> None:
        if self._job is not job:
            return
        ended = job.poll()
        if ended is None:
            self.root.after(80, self._poll, job, then)
            return
        self._job = None
        found, problem = ended
        self._failed(problem) if problem else then(found)

    def remove(self, service: Service) -> None:
        if self._job:
            return
        self.remove_button.state(["disabled"])
        store = self.accounts.store(service)
        self._start(lambda _job: service.disconnect(store), self._removed)

    def _removed(self, warning: str) -> None:
        self._page(self._fill_choices)
        self._tell(warning)
        self.on_change()

    def back(self) -> None:
        if self._job:
            self._job.stop.set()
        self._page(self._fill_choices)

    def close(self) -> None:
        if self._job:
            self._job.stop.set()
            self._job = None
        self.window.destroy()
        if isinstance(self.parent, tk.Toplevel) and self.parent.winfo_exists():
            self.parent.grab_set()
