"""The AI chat page: the user's own AI, asked about the open project.

Like the rest of the window it is drawn on the canvas, except for two text boxes: what was said, and what the user is
writing. Nothing is sent until they press Send. What goes with a message is named beside it, and shown in full by
"See what is sent".
"""
from __future__ import annotations

import re
import time
import tkinter as tk
from pathlib import Path

from ..ai.accounts import DEEPSEEK
from ..ai.answers import Answers, new_id
from ..core import ask_ai
from ..core.ask_ai import visible_text
from ..core.projects import Project, ProjectError
from . import theme as T
from .ask_ai import _Background, _dialog, _money, _show
from .scene import THUMB, Thumb
from .widgets import DarkText, make_button

_MARKS = re.compile(r"(\*\*(?=\S).+?(?<=\S)\*\*|`[^`]+`)")
WHY = "Why did this fail, and what should I try first?"
MEANS = "What does this result mean, and what should I do next?"
RIGHT, ROUND = 8, 10  # the space to the right of what the user said, and how round its corners are
# An AI is sent the chat again with every message. Once that is over MEMORY characters, the oldest questions are left out
# until it is half of that. Doing it seldom keeps the services' lower price for text they were sent before.
MEMORY, MOST_PASTED, MOST_KEPT = 40_000, 100_000, 1_000_000
LINE = "Your AI no longer gets what is above this line. That keeps messages cheap."
HIDDEN = ("VitaForge takes out user names, folders and email addresses it recognises, but it can miss some. The text can "
          "include a few lines of the game's code or messages.")


class Conversation:
    """One chat, with what the user is writing in it. It can end while another project is open."""

    def __init__(self, project: Project, answers: Answers, chat: str | None = None):
        self.project, self.answers = project, answers
        self.id = chat or new_id()
        self.said = answers.load(self.id) if chat else []
        self.draft = ""
        self.chosen: str | None = None  # the result to send, if the user chose one
        # Leaving things out lasts until the user presses "Add it", also after a restart.
        self.left_out = bool(self.said and self.said[-2].get("left_out"))
        self.job: _Background | None = None
        self.asked: dict = {}  # the turn that is being answered
        self.answering = None
        self.note, self.note_colour = "", T.BLOCKER

    def results(self, start: int = 0) -> list[str]:
        """The results that went with the questions. A chat from before there was a chat page is named after its result."""
        return [turn["about"] for turn in self.said[start:] if turn.get("about")] + [self.id] * (start == 0)

    def known(self) -> list[str]:
        """The results in what the AI still gets."""
        return self.results(self.start())

    def start(self) -> int:
        """The place in `said` from which the AI gets the chat."""
        sizes = [len(ask["content"]) + len(answer["content"]) for ask, answer in zip(self.said[::2], self.said[1::2])]
        start = size = 0
        for place, more in enumerate(sizes):
            size += more
            if size > MEMORY:
                while start < place and size > MEMORY // 2:
                    size -= sizes[start]
                    start += 1
        return 2 * (start if size <= MOST_PASTED else len(sizes))  # over that, the last question alone is too much

    def history(self) -> list[dict]:
        """What the AI gets again with the next message."""
        return [{"role": turn["role"], "content": turn["content"]} for turn in self.said[self.start():]]


class Chat:
    """The page. `app` is the window it is part of, which knows the project and its results."""

    def __init__(self, app):
        self.app, self.scene = app, app.scene
        self.now: Conversation | None = None
        self._open: dict[Path, Conversation] = {}  # each project's, since the window was opened
        self._texts: dict[object, str] = {}  # what goes with a message, by result, as VitaForge wrote it
        self._changed: dict[tuple, str] = {}  # and as the user changed it, by project and result
        self._go_to: str | None = None  # the result to show the question about
        self._written: tuple | None = None
        self._seen_to: tuple | None = None
        self._cost = ""
        self._lines: dict[tuple, list[str]] = {}  # of what the user said, as they are shown
        self._edges: dict[tuple, tk.PhotoImage] = {}
        self.talk = tk.Text(self.scene, bg=T.PANEL, fg=T.TEXT, font=T.FONT, wrap="word", relief="flat", bd=0, width=1,
                            height=1, highlightthickness=0, padx=14, pady=6, insertbackground=T.TEXT, state="disabled")
        self._tags = dict((
            ("who", {"font": T.FONT_BOLD, "foreground": T.ACCENT, "spacing1": 14, "spacing3": 4}),
            ("mine", {"background": T.PANEL_ALT, "lmargincolor": T.PANEL, "rmargincolor": T.PANEL, "rmargin": RIGHT}),
            ("edge", {"font": (T.FONT[0], 1)}),
            ("strong", {"font": T.FONT_BOLD}), ("code", {"font": T.FONT_MONO, "foreground": T.INFO, "lmargin1": 12, "lmargin2": 12}),
            ("small", {"font": T.FONT_SMALL, "foreground": T.MUTED, "spacing1": 4}),
            ("link", {"font": T.FONT_SMALL, "foreground": T.ACCENT}), ("line", {"justify": "center", "spacing1": 14}),
        ))
        for tag, options in self._tags.items():
            self.talk.tag_configure(tag, **options)
        self.talk.tag_bind("link", "<Enter>", lambda _event: self.talk.config(cursor="hand2"))
        self.talk.tag_bind("link", "<Leave>", lambda _event: self.talk.config(cursor=""))
        self.entry = tk.Text(self.scene, bg=T.SELECTED, fg=T.TEXT, font=T.FONT, wrap="word", relief="flat", bd=0, width=1,
                             height=1, highlightthickness=0, padx=8, pady=6, insertbackground=T.TEXT, undo=True)
        self.entry.bind("<Return>", self._return)
        self.entry.bind("<KP_Enter>", self._return)
        self.entry.bind("<Tab>", lambda _event: self.scene.enter_from(1))
        self.entry.bind("<Shift-Tab>", lambda _event: self.scene.enter_from(-1))
        self.entry.bind("<Prior>", lambda _event: self._page(-1))
        self.entry.bind("<Next>", lambda _event: self._page(1))
        self.entry.bind("<<Modified>>", self._typed)
        self._items = [self.scene.create_window(0, 0, window=box, anchor="nw", state="hidden", tags=("keep",))
                       for box in (self.talk, self.entry)]
        self._thumb = Thumb(self.scene, "chat", (0, 0, 0, 0), T.PANEL, self.talk.yview_moveto)
        self.talk.configure(yscrollcommand=self._scrolled)

    # ------------------------------------------------------------------ which chat

    def open_project(self) -> None:
        """Show the open project's chat. One that is still being answered elsewhere carries on by itself."""
        self._keep_draft()
        project, self._texts = self.app.project, {}
        if project is None:
            self.now = None
            return
        now = self._open.get(project.root)
        if now is None or now.project.id != project.id:
            answers = Answers(project)
            now = Conversation(project, answers, answers.current())
        self._show_conversation(now)

    def forget(self, folder: Path) -> None:
        """A project's files have gone, so an answer that is still coming has nowhere to be kept."""
        gone = self._open.pop(folder, None)
        if gone and gone.job:
            gone.job.stop.set()
            gone.job = None

    def _show_conversation(self, now: Conversation) -> None:
        self.now = self._open[now.project.root] = now
        self._fill_entry(now.draft)

    def _keep_draft(self) -> None:
        if self.now:
            self.now.draft = self.entry.get("1.0", "end-1c")

    def clear(self) -> None:
        """Start again on an empty page. What was said stays in the chat log."""
        now = self.now
        if now.job or not now.said:
            return
        try:
            now.answers.save(now.id, now.said, cleared=True)
        except OSError as exc:
            self._tell(f"The chat could not be cleared: {exc.strerror or exc}")
            return
        self._keep_draft()
        empty = Conversation(now.project, now.answers)
        empty.draft = now.draft
        self._show_conversation(empty)
        self.app._set_status("Chat cleared. What was said is still in the chat log.")
        self.app._refresh()
        self.entry.focus_set()

    def ask_about(self, report: str, question: str) -> bool:
        """Go to the answer about a result, or put a question in the box that the user can change before sending it.
        Returns whether the answer is only in the log."""
        now = self.now
        if now.job:
            return False
        if report not in now.known():
            now.chosen = report  # goes with the next message
        if report in now.results():
            self._go_to, self._written = report, None
            return False
        if report in now.answers.answered():
            return True
        self._keep_draft()
        self._fill_entry(now.draft if now.draft.strip() and now.draft not in (WHY, MEANS) else question)
        if now.left_out:
            now.note, now.note_colour = "The result is left out, as you chose before. Press Add it to send it too.", T.MUTED
        return False

    def show_log(self, report: str | None = None) -> None:
        """Everything that was ever said in this project, also before the chat was cleared. It opens at the last question
        about a result, or at the last of all."""
        answers = self.now.answers
        window, box, buttons = self._text_window(
            "Chat log", f"Everything said about {self.now.project.name}",
            "Clearing the chat does not change this log, and opening it sends nothing.", "", "")
        box.config(font=T.FONT, bg=T.PANEL)
        for tag, options in self._tags.items():
            box.tag_configure(tag, **options)
        box.tag_configure("day", font=T.FONT_SECTION, spacing1=18, spacing3=4)
        for number, chat in enumerate(reversed(answers.chats())):
            last = time.localtime(answers.when(chat))
            box.insert("end-1c", f"{last.tm_mday} {time.strftime('%B %Y, %H:%M', last)}\n", "day")
            for place, turn in enumerate(answers.load(chat)):
                if turn["role"] != "user":
                    box.insert("end-1c", f"{turn.get('ai') or DEEPSEEK.name}\n", "who")
                    self._write_answer(box, turn["content"])
                    continue
                if report in (None, turn.get("about"), chat if place == 0 else ""):
                    self._start_mark(box, "wanted")
                typed = visible_text(self._typed_part(turn)).strip()
                box.insert("end-1c", "You\n", "who", f"{typed}\n")
                if turn["content"].strip() != typed:
                    box.insert("end-1c", f"Also sent: {turn.get('about_words') or 'the details of the problem'}.  ", "small")
                    self._link(box, f"{number}-{place}", "See everything sent", lambda turn=turn: self.see_sent(turn))
                    box.insert("end-1c", "\n")
        box.config(state="disabled")
        make_button(buttons, "Close", window.destroy, kind="primary").pack(side="right")
        self._log_window, self._log_box = window, box
        _show(window, self.app.root, box)
        box.update_idletasks()
        if "wanted" in box.mark_names():
            box.yview("wanted")

    # ------------------------------------------------------------------ what goes with a message

    def _report(self) -> str | None:
        """The result that goes with the next message: the one chosen, a failure, or the latest."""
        reports = self.app.project.reports
        return self.now.chosen or self.app._failed or (reports[-1]["id"] if reports else None)

    def _attached(self) -> tuple[str, str] | None:
        """(id, name) of what the AI has not been sent yet, if anything."""
        report = self._report()
        if report is None:
            return None if self.now.said else ("", "the game's name and which files you added")
        if report in self.now.known():
            return None
        entry = next((entry for entry in self.app.project.reports if entry["id"] == report), None)
        if entry is None:
            return None
        title, outcome, _ = self.app._history_label(entry)
        return report, f"{title[:1].lower()}{title[1:]} of {entry.get('artifact_name', 'the game')} ({outcome[:1].lower()}{outcome[1:]})"

    def _background_key(self, report: str) -> object:
        project = self.app.project
        return report, *((kind, item["path"]) for kind, item in sorted(project.artifacts.items()))

    def _change_key(self, report: str) -> tuple:
        """Without the game's files, so that adding one does not bring back what the user took out."""
        return self.app.project.root, self.app.project.id, report

    def _background(self, report: str) -> str:
        """The text that goes with a message, as the user last left it."""
        if (changed := self._changed.get(self._change_key(report))) is not None:
            return changed
        key = self._background_key(report)
        if key not in self._texts:
            self._texts[key] = self._write_background(report)
        return self._texts[key]

    def _write_background(self, report: str) -> str:
        project, result, log = self.app.project, None, ""
        if report:
            result = self.app.store.load_result(project, report)
            if kind := ask_ai.failed_run(result):
                log = ask_ai.read_log(self.app._report_folder(report), kind)
        return ask_ai.background(result, log, game=project.name,
                                 files={kind: item["path"] for kind, item in project.artifacts.items()})

    def _message(self, typed: str) -> dict:
        """The user's next turn, with everything that is sent in `content`. Can raise ProjectError."""
        turn = {"role": "user", "content": typed, "typed": typed, "cost": None, "cut": False}
        if (attached := self._attached()) and not self.now.left_out:
            report, words = attached
            turn.update(content=f"{typed}\n\n{self._background(report)}", about_words=words)
            if report:
                turn["about"] = report
        if self.now.left_out:
            turn["left_out"] = True
        return turn

    def leave_out(self) -> None:
        self.now.left_out, self.now.note = not self.now.left_out, ""
        self.app._draw()

    def see_what_is_sent(self) -> None:
        """Everything that goes with the next message, to read and to change."""
        try:
            report, words = self._attached()
            text = self._background(report)
        except ProjectError as exc:
            self._tell(str(exc))
            return
        key = self._change_key(report)

        def use():
            changed = box.get("1.0", "end-1c")
            if changed == self._texts.get(self._background_key(report)):
                self._changed.pop(key, None)
            else:
                self._changed[key] = changed
            self.app._draw()
            window.destroy()

        def put_back():
            box.delete("1.0", "end")
            box.insert("1.0", self._write_background(report))
        window, box, buttons = self._text_window(
            "What is sent", f"With your message: {words}",
            "This goes after what you type" + (f", together with {self._sent_again()}. " if self.now.history() else ". ")
            + "You can change or delete any of it."
            + (f" {self.app._ai.cost_note([*self.now.history(), {'content': text}])}" if self.app._ai else ""), text)
        make_button(buttons, "Use this", use, kind="primary").pack(side="right", padx=(8, 0))
        make_button(buttons, "Cancel", window.destroy).pack(side="right")
        make_button(buttons, "Put it back", put_back, kind="ghost").pack(side="left")
        self._sent_window, self._sent_box, self._use_sent = window, box, use
        _show(window, self.app.root, box)

    def see_sent(self, turn: dict) -> None:
        """Everything that went with a message that was sent."""
        window, box, buttons = self._text_window("What was sent", "Everything that was sent",
                                                 "Your AI was also sent what was said just before it in the chat.", turn["content"])
        box.config(state="disabled")
        make_button(buttons, "Close", window.destroy, kind="primary").pack(side="right")
        self._sent_window, self._sent_box = window, box
        _show(window, self.app.root, box)

    def _sent_again(self) -> str:
        return "what is below the line in this chat" if self.now.start() else "everything said in this chat"

    def _text_window(self, title: str, heading: str, about: str, text: str, warning: str = HIDDEN) -> tuple:
        window, body = _dialog(self.app.root, title)
        window.geometry("800x640")
        window.minsize(560, 420)
        window.bind("<Escape>", lambda _event: window.destroy())
        labels = [tk.Label(body, text=words, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w", wraplength=740)
                  for words, font, colour in ((heading, T.FONT_SECTION, T.TEXT), (about, T.FONT, T.TEXT),
                                              (warning, T.FONT, T.WARNING)) if words]
        for label in labels:
            label.pack(fill="x", pady=(0, 8))
        body.bind("<Configure>", lambda event: [label.config(wraplength=max(100, event.width - 8)) for label in labels])
        buttons = tk.Frame(body, bg=T.PANEL)
        buttons.pack(side="bottom", fill="x", pady=(10, 0))
        box = DarkText(body, bg=T.BG, fg=T.TEXT, insertbackground=T.TEXT, wrap="word", relief="flat", bd=0,
                       highlightthickness=0, padx=12, pady=10, font=T.FONT_MONO, undo=True)
        box.pack(fill="both", expand=True)
        box.insert("1.0", text)
        box.edit_reset()
        return window, box, buttons

    # ------------------------------------------------------------------ writing and sending

    def _fill_entry(self, text: str) -> None:
        self.entry.delete("1.0", "end")
        self.entry.insert("1.0", text)
        self.entry.edit_reset()
        self.entry.edit_modified(False)

    def _typed(self, _event=None) -> None:
        if self.entry.edit_modified():
            self.entry.edit_modified(False)
            if self.now and (self.now.note or self._cost != self._cost_note()):
                self.now.note = ""
                self.app._draw()

    def _return(self, event) -> str | None:
        if event.state & 1:  # Shift starts a new line
            return None
        if self.app._ai and not self.now.job:
            self.send()
        return "break"

    def _page(self, step: int) -> str:
        self.talk.yview_scroll(step, "pages")
        return "break"

    def suggest(self, question: str) -> None:
        self._fill_entry(question)
        self.now.note = ""
        self.app._draw()
        self.entry.focus_set()

    def _tell(self, text: str, colour: str = T.BLOCKER) -> None:
        self.now.note, self.now.note_colour = text, colour
        self.app._draw()

    def _next(self) -> dict | None:
        """What Send or Copy uses, or None once the user has been told what is wrong."""
        typed = self.entry.get("1.0", "end-1c").strip()
        if not typed:
            self._tell("Write a question first.")
            return None
        try:
            return self._message(typed)
        except ProjectError as exc:
            self._tell(str(exc))
            return None

    def copy(self) -> None:
        if turn := self._next():
            self._copy(turn["content"], "Copied, with what VitaForge knows about the game. Now paste it into your AI.")

    def _copy(self, text: str, done: str) -> None:
        try:
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(text)
        except tk.TclError as exc:
            self._tell(f"Could not copy: {exc}")
            return
        self._tell(done, T.SUCCESS)

    def send(self) -> None:
        now, ai = self.now, self.app._ai  # the one the page names, whatever another window has chosen since
        if now.job or not ai or not (turn := self._next()):
            return
        if sum(len(said["content"]) for said in now.said) > MOST_KEPT:
            self._tell("This chat is too long to go on. Press Clear chat to start again. The chat log keeps this one.")
            return
        now.asked, now.answering, now.note = turn, ai, ""
        messages = [*now.history(), {"role": "user", "content": turn["content"]}]
        store = self.app.accounts.store(ai)
        now.job = _Background(lambda job: ai.ask(store, messages, job.hear, job.stop))
        self._fill_entry("")
        self._seen_to = None
        self.app._draw()
        self.app.root.after(100, lambda: self._poll(now))

    def stop(self) -> None:
        now = self.now
        if now.job:
            now.job.stop.set()
            self._give_back(now, f"Stopped. {now.answering.name} may still count what it had done so far.")

    def _give_back(self, now: Conversation, problem: str) -> None:
        """No answer: put the question back where it can be changed or sent again."""
        now.job, now.note, now.note_colour = None, problem, T.BLOCKER
        shown = now is self.now
        writing = (self.entry.get("1.0", "end-1c") if shown else now.draft).strip()
        now.draft = now.asked["typed"] + (f"\n\n{writing}" if writing else "")
        if shown:
            self._fill_entry(now.draft)
            self.app._draw()

    def _poll(self, now: Conversation) -> None:
        job = now.job
        if job is None:
            return
        ended = job.poll()
        if ended is None:
            if now is self.now:
                self._show_progress(now)
            self.app.root.after(150, lambda: self._poll(now))
            return
        answer, problem = ended
        if problem:
            self._give_back(now, problem)
            return
        now.job = None
        if not now.asked.get("left_out"):
            now.chosen = None
        now.said += [now.asked, {"role": "assistant", "content": answer.text, "cost": answer.cost, "cut": answer.cut,
                                 "ai": now.answering.name}]
        try:
            now.answers.save(now.id, now.said)
        except OSError as exc:
            now.note = f"The answer could not be saved in the project, so copy it if you want to keep it: {exc.strerror or exc}"
            now.note_colour = T.BLOCKER
        self.app._set_status(f"{now.answering.name} answered." if now is self.now
                             else f"{now.answering.name} answered in {now.project.name}.")
        if now is self.now:
            self.app._refresh()

    # ------------------------------------------------------------------ what was said

    def _show_progress(self, now: Conversation) -> None:
        job, talk = now.job, self.talk
        if self._written is None or self._written[0] is not now:
            return  # the page is not on the screen
        doing = "is writing…" if job.text else "is thinking, which can take a minute or two…"
        talk.config(state="normal")
        talk.delete("answer", "end-1c")
        if job.text:
            self._write_answer(talk, job.text)
        talk.insert("end-1c", f"{now.answering.name} {doing} {int(time.monotonic() - job.started)} s\n", "small")
        talk.config(state="disabled")
        self._keep_in_view()

    def _keep_in_view(self) -> None:
        """Keep the last question at the top while its answer comes, unless the user has scrolled."""
        if self._seen_to is None or self._seen_to[0] == self.talk.yview()[0] or self._seen_to[1] == self.talk.index("@0,0"):
            self.talk.yview("asked")
            self.talk.update_idletasks()
            self._seen_to = self.talk.yview()[0], self.talk.index("@0,0")

    @staticmethod
    def _typed_part(turn: dict) -> str:
        """What the user typed. Before there was a chat page, a question was a page of text written for them."""
        if "typed" in turn:
            return turn["typed"]
        text = turn["content"].strip()
        return "What went wrong, and what should I change?" if text.startswith("I'm using VitaForge") else text

    def _write_talk(self) -> None:
        now, start = self.now, self.now.start()
        turns = [*now.said, now.asked] if now.job else now.said
        wanted = (now, len(turns), start, bool(now.job), self.scene.itemcget(self._items[0], "width"),
                  "" if turns else self._greeting())
        if self._written == wanted:
            return
        talk, self._written = self.talk, wanted
        talk.config(state="normal")
        talk.delete("1.0", "end")
        talk.mark_unset("wanted")
        for tag in talk.tag_names():
            if tag.startswith(("press-", "left-")):
                talk.tag_delete(tag)
        if not turns:
            talk.insert("end-1c", "VitaForge\n", "who")
            talk.insert("end-1c", self._greeting() + "\n")
        for place, turn in enumerate(turns):
            if start and place == start:
                talk.insert("end-1c", f"{LINE}\n", ("small", "line"))
            if turn["role"] == "user":
                self._start_mark(talk, "asked")
                if self._go_to and self._go_to in (turn.get("about"), now.id if place == 0 else ""):
                    self._start_mark(talk, "wanted")
                self._write_question(place, turn)
            else:
                talk.insert("end-1c", f"{turn.get('ai') or DEEPSEEK.name}\n", "who")
                self._write_answer(talk, turn["content"])
                notes = ["The answer stopped before it was finished. Ask it to go on. "] if turn.get("cut") else []
                if turn.get("cost") is not None:
                    notes.append(f"This answer cost {_money(turn['cost'])}. ")
                talk.insert("end-1c", "".join(notes), "small")
                self._link(talk, place, "Copy answer", lambda turn=turn: self._copy(turn["content"], "Copied the answer."))
                talk.insert("end-1c", "\n", "small")
        if now.job:
            talk.insert("end-1c", f"{now.answering.name}\n", "who")
            self._start_mark(talk, "answer")
        elif start and start == len(turns):
            talk.insert("end-1c", f"{LINE}\n", ("small", "line"))
        talk.config(state="disabled")
        self._seen_to = None
        if now.job:
            self._show_progress(now)
        elif self._go_to and "wanted" in talk.mark_names():
            talk.yview("wanted")
        elif turns:
            self._keep_in_view()
        self._go_to = None

    @staticmethod
    def _start_mark(talk: tk.Text, name: str) -> None:
        talk.mark_set(name, "end-1c")
        talk.mark_gravity(name, "left")

    def _write_question(self, place: int, turn: dict) -> None:
        """The question as a bubble on the right, as wide as its longest line."""
        talk, scene, left = self.talk, self.scene, f"left-{place}"
        typed, see = visible_text(self._typed_part(turn)).strip(), "See everything sent"
        most = int(scene.itemcget(self._items[0], "width")) - 2 * 14 - RIGHT
        room = round(most * .8) - 2 * ROUND - 4
        if (typed, room) not in self._lines:  # measuring is slow, and a long chat is written again after each answer
            self._lines[typed, room] = scene.wrap(typed, T.FONT, room)
        lines, also = self._lines[typed, room], ""
        if turn["content"].strip() != typed:
            also = scene.shorten(f"Also sent: {turn.get('about_words') or 'the details of the problem'}.", T.FONT_SMALL,
                                 room - scene.width_of(see, T.FONT_SMALL) - 12) + "  "
        wide = 2 * ROUND + 4 + max([scene.width_of(line, T.FONT) for line in lines]
                                   + [scene.width_of(also + see, T.FONT_SMALL)] * bool(also))
        talk.tag_configure(left, lmargin1=most - wide, lmargin2=most - wide)
        if place:
            talk.insert("end-1c", "\n")

        def picture(kind: str) -> None:
            talk.image_create("end-1c", image=self._bubble(wide, kind))
            for tag in ("mine", left) if kind == "side" else ("edge", left):
                talk.tag_add(tag, "end-2c")
        picture("top")
        talk.insert("end-1c", "\n", ("edge", left))
        for line in lines:
            picture("side")
            talk.insert("end-1c", f"{line}\n", ("mine", left))
        if also:
            picture("side")
            talk.insert("end-1c", also, ("mine", left, "small"))
            self._link(talk, place, see, lambda: self.see_sent(turn), "mine", left)
            talk.insert("end-1c", "\n", ("mine", left, "small"))
        picture("bottom")
        talk.insert("end-1c", "\n", ("edge", left))

    def _bubble(self, wide: int, kind: str) -> tk.PhotoImage:
        """A bubble's top or bottom, or the space at the left of a line. Tk gives text a square background only."""
        wide = ROUND if kind == "side" else wide
        if (wide, kind) not in self._edges:
            look, image = self.scene.look, tk.PhotoImage(master=self.talk, width=wide, height=1 if kind == "side" else ROUND)
            image.put(T.PANEL_ALT, to=(0, 0, wide, image.height()))
            for side, x in (("w", 0), ("e", wide - ROUND)) if kind != "side" else ():
                corner = look.corner(T.PANEL_ALT, T.PANEL, ROUND, ("n" if kind == "top" else "s") + side)
                image.tk.call(image, "copy", corner, "-to", x, 0)
            self._edges[wide, kind] = image
        return self._edges[wide, kind]

    @staticmethod
    def _link(talk: tk.Text, place: object, text: str, command, *tags: str) -> None:
        tag = f"press-{place}"
        talk.insert("end-1c", text, (*tags, "small", "link", tag))
        talk.tag_bind(tag, "<ButtonRelease-1>", lambda _event: command())

    @staticmethod
    def _write_answer(talk: tk.Text, text: str) -> None:
        """Add an answer at the end, with the few marks AIs use for headings, bold and code."""
        code = False
        for line in visible_text(text).strip("\n").split("\n"):
            if line.lstrip().startswith("```"):
                code = not code
            elif code:
                talk.insert("end-1c", line + "\n", "code")
            elif re.match(r"#{1,6} ", line):
                talk.insert("end-1c", line.lstrip("# ").replace("**", "") + "\n", "strong")
            else:
                for place, part in enumerate(_MARKS.split(line)):
                    if place % 2:  # every second part is one that the pattern found, with both its marks
                        tag, width = ("strong", 2) if part.startswith("**") else ("code", 1)
                        talk.insert("end-1c", part[width:-width].replace("`", ""), tag)
                    else:
                        talk.insert("end-1c", part)
                talk.insert("end-1c", "\n")

    # ------------------------------------------------------------------ drawing

    def hide(self) -> None:
        for item in self._items:
            self.scene.itemconfigure(item, state="hidden")

    def _scrolled(self, first, last) -> None:
        self._thumb.first, self._thumb.last = float(first), float(last)
        if self.scene.itemcget(self._items[0], "state") == "normal":
            self._thumb.draw()

    def _place(self, item: int, x: float, y: float, right: float, bottom: float) -> None:
        self.scene.coords(item, round(x), round(y))
        self.scene.itemconfigure(item, width=max(1, round(right - x)), height=max(1, round(bottom - y)), state="normal")

    def _cost_note(self) -> str:
        now, ai = self.now, self.app._ai
        if not ai:
            if self.app._ai_problem:
                return f"{self.app._ai_problem}. You can still copy your question and paste it into any AI you use."
            return ("No AI is connected yet. Connect yours to get answers here, or copy your question and paste it into "
                    "any AI you use.")
        turn = {"content": self.entry.get("1.0", "end-1c")}
        try:
            turn = self._message(turn["content"])
        except ProjectError:
            pass  # said when they press Send
        spent = sum(turn.get("cost") or 0 for turn in now.said)
        parts = ["your message"] + ["what is named above"] * (len(turn["content"]) > len(turn.get("typed", turn["content"])))
        parts += [self._sent_again()] * bool(now.history())
        given = f"{', '.join(parts[:-1])} and {parts[-1]}" if len(parts) > 1 else parts[0]
        return (f"Press Enter to send. {ai.name} gets {given}. {ai.brief_cost([*now.history(), turn])}"
                + (f" So far this chat has cost {_money(spent)}." if spent else ""))

    def draw(self, top: float, width: int, bottom: int, x: float, right: float) -> None:
        scene, now, ai = self.scene, self.now, self.app._ai
        tall, small = scene.button_height(), scene.line(T.FONT_SMALL)
        # The heading and what can be done with the whole chat.
        left = right
        if not (now.job or not now.said):
            left = scene.button("clear", left - scene.button_width("Clear chat"), top, "Clear chat", self.clear).home[0] - 8
        if self.app._answered:
            left = scene.button("log", left - scene.button_width("Chat log"), top, "Chat log", self.show_log).home[0] - 8
        fixable = ai and now.said and self.app._can_fix(self.app._latest) and self.app._latest["id"] in now.results()
        if fixable:
            left = self.app._button("fix", left, top, "Try to fix it", lambda: self.app._open_fix(self.app._latest["id"]),
                                    right=True).home[0] - 8
        y = scene.text(x, top - 3, f"Chat with {ai.name}" if ai else "AI chat", T.FONT_HEADLINE, width=left - x)
        y = scene.text(x, y, "An AI can be wrong. Keep a copy of a file before you change it.", T.FONT_SMALL, T.MUTED, left - x)
        y = max(y, top + tall) + 12

        # From the bottom up: the cost, what the user writes, and what goes with it.
        self._cost = self._cost_note()
        end = bottom - 12 - scene.height_of(self._cost, T.FONT_SMALL, right - x - 8)
        scene.text(x + 4, end, self._cost, T.FONT_SMALL, T.MUTED, right - x - 8)
        end -= 8
        attached = self._attached()
        strip = tall + 4 if attached and not now.job else 0
        body = max(3 * scene.line(T.FONT) + 14, 2 * tall + 8 if not ai else 0)
        box = end - strip - body - 12
        scene.rounded((x, box, right, end), T.SELECTED, T.BG, 12)
        at = box + 6
        if strip:
            see, leave = "See what is sent", "Add it" if now.left_out else "Leave it out"
            edge = right - 8
            edge = scene.button("leave", edge - scene.button_width(leave), at, leave, self.leave_out, kind="ghost",
                                back=T.SELECTED).home[0]
            if not now.left_out:
                edge = scene.button("sent", edge - scene.button_width(see), at, see, self.see_what_is_sent, kind="ghost",
                                    back=T.SELECTED).home[0]
            words = f"Not sent: {attached[1]}" if now.left_out else f"Will also send: {attached[1]}"
            scene.text(x + 16, at + (tall - small) / 2, scene.shorten(words, T.FONT_SMALL, edge - x - 24), T.FONT_SMALL,
                       T.MUTED if now.left_out else T.TEXT)
            at += strip
        if now.job:
            name = scene.button("stop", right - 10 - scene.button_width("Stop"), end - 8 - tall, "Stop", self.stop, back=T.SELECTED)
        elif ai:
            name = scene.button("send", right - 10 - scene.button_width("Send"), end - 8 - tall, "Send", self.send,
                                kind="primary", back=T.SELECTED)
            name = scene.button("copy", name.home[0] - 4 - scene.button_width("Copy"), end - 8 - tall, "Copy", self.copy,
                                kind="ghost", back=T.SELECTED)
        else:
            wide = max(scene.button_width(text) for text in ("Connect your own AI", "Copy question"))
            name = scene.button("connect", right - 10 - wide, end - 8 - tall, "Connect your own AI",
                                self.app._open_ai_settings, kind="primary", width=wide, back=T.SELECTED)
            scene.button("copy", right - 10 - wide, end - 16 - 2 * tall, "Copy question", self.copy, width=wide, back=T.SELECTED)
        self._place(self._items[1], x + 8, at, name.home[0] - 10, end - 7)
        scene.after_last = self.entry
        end = box - 10
        if now.note:
            end -= scene.height_of(now.note, T.FONT, right - x - 8)
            scene.text(x + 4, end, now.note, T.FONT, now.note_colour, right - x - 8)
            end -= 8

        # What was said, with something to start with under it.
        if not (now.said or now.job):
            end -= tall
            at = x
            for number, (label, question) in enumerate(self._ideas()):
                if at + scene.button_width(label) <= right:
                    at = scene.button(f"idea-{number}", at, end, label, lambda question=question: self.suggest(question)
                                      ).home[2] + 8
            end -= 10
        scene.rounded((x, y, right, end), T.PANEL, T.BG, 12)
        self._place(self._items[0], x + 4, y + 8, right - 6 - THUMB - 4, end - 8)
        self._thumb.box = (right - 6 - THUMB, y + 8, right - 6, end - 8)
        scene.update_idletasks()
        self._write_talk()
        self._thumb.draw()

    def _ideas(self) -> list[tuple[str, str]]:
        """(label, question) for the buttons that start a chat."""
        report, good = self._report(), ("Good choice for the Vita?", "Is this game a good choice for the Vita?")
        if report and report == self.app._failed:
            return [("Why did it fail?", WHY), ("Explain the error", "Explain the error in simple words."), good]
        if report:
            return [("What does the result mean?", MEANS), good,
                    ("What about a real Vita?", "What could go wrong on a real Vita?")]
        return [("What do I need?", "What do I need to put a game on the Vita?"),
                ("Which games are easiest?", "Which kinds of games are easiest to move to the Vita?"), good]

    def _greeting(self) -> str:
        """What stands in an empty chat. It is VitaForge's own, so it is not sent."""
        ai = self.app._ai
        report = self._report()
        start = ("The latest build or test failed, so that is a good place to start." if report and report == self.app._failed else
                 "Ask what the latest result means, or anything else you want to know." if report else
                 "Ask what you need, or whether a game is a good choice.")
        return (f"This is the place to ask about {self.now.project.name}. {start}\n"
                + (f"{ai.name} answers here. Nothing is sent until you press Send." if ai else
                   "Connect your own AI to get answers here, or copy your question into any AI."))
