"""What the main window shows: the project list, the start page, Tools and Results.

Every page is drawn again from what `_gather` read, so nothing here touches the disk.
"""
from __future__ import annotations

import os
import tkinter as tk
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..core.ai_changes import AiChanges
from ..core import ask_ai, emulator, packaging
from ..core.projects import ARTIFACT_KINDS, ProjectError, can_reach
from ..core.reports import LEVEL_LABELS, SEVERITY_LABELS
from ..core.service import InspectionService
from . import theme as T
from .ask_ai import _store_problem
from .scene import THUMB, Scene, Thumb

SIDE, FOOT, EDGE = 244, 48, 32  # the sidebar's width, the status bar's height and the space around a page
FILE_LABELS = {"source": "Source folder", "executable": "Windows program", "vpk": "Vita package"}
FILE_NAMES = {"source": "source folder", "executable": "Windows program", "vpk": "Vita package"}  # in a sentence
FILE_ICONS = {"source": "folder-muted", "executable": "window-muted", "vpk": "package-muted"}
FILE_CHOOSE = {"source": "Choose folder", "executable": "Choose .exe or .dll", "vpk": "Choose .vpk"}
FILE_EMPTY = {
    "source": "The game's C or C++ code. Building needs this.",
    "executable": "Can be checked, but not made into a Vita game.",
    "vpk": "None yet. A finished build is added here.",
}
CHECK_TITLES = {"source": "Source check", "executable": "Program check", "vpk": "Package check"}
RUN_HEADLINES = {
    "Built": "The build worked", "Build failed": "The build failed", "Stayed up": "The game stayed up",
    "Stopped": "The game stopped", "Did not start": "The game did not start",
}
GOOD_OUTCOMES = {packaging.VERDICTS["built"], emulator.VERDICTS["stayed-up"]}
CAPABILITY_KEY = ("Supported: works today. Experimental: narrow or unverified. Unsupported: not available. "
                  "Unknown: cannot be determined yet.")


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}{'' if number == 1 else 's'}"


def _when(created_at: object) -> str:
    """A saved UTC time in this PC's time zone."""
    try:
        moment = datetime.fromisoformat(str(created_at).replace("Z", "+00:00")).astimezone()
    except (ValueError, OverflowError, OSError):
        return str(created_at)
    if moment.date() == datetime.now().date():
        return f"Today, {moment:%H:%M}"
    return f"{moment.day} {moment:%b %Y, %H:%M}"


def title_of(result: dict) -> str:
    """What was run. Builds and emulator tests name themselves."""
    return str(result.get("title") or CHECK_TITLES.get(result.get("kind"), "Check"))


def _outcome(blockers: int, warnings: int) -> tuple[str, str]:
    if blockers:
        return f"{_count(blockers, 'blocker')} found", T.BLOCKER
    if warnings:
        return f"{_count(warnings, 'warning')}, no blockers", T.WARNING
    return "No blockers found", T.SUCCESS


class Pages:
    """The drawing half of VitaForgeApp, which holds the state and does the work."""

    def _build_shell(self) -> None:
        self.scene = Scene(self.root)
        self.scene.pack(fill="both", expand=True)
        # The one other widget: a report can be long, and its text can be selected. It is made once and only shown,
        # hidden and refilled.
        self._report_text = tk.Text(
            self.scene, bg=T.PANEL, fg=T.TEXT, font=T.FONT, wrap="word", relief="flat", bd=0, width=1, height=1,
            highlightthickness=0, padx=12, pady=4, insertbackground=T.TEXT, state="disabled")
        self._configure_report_tags(self._report_text)
        self._report_item = self.scene.create_window(0, 0, window=self._report_text, anchor="nw", state="hidden",
                                                     tags=("keep",))
        self._report_thumb = Thumb(self.scene, "report", (0, 0, 0, 0), T.PANEL, self._report_text.yview_moveto)
        self._report_text.configure(yscrollcommand=self._report_scrolled)
        self._report_text.bind("<Tab>", lambda _event: self.scene.enter_from(1))
        self._report_text.bind("<Shift-Tab>", lambda _event: self.scene.enter_from(-1))
        for keys, step in (("<Up>", -1), ("<Down>", 1)):
            self.scene.bind(keys, lambda _event, step=step: self._arrow(step))
        self._size = (0, 0)
        self.scene.bind("<Configure>", self._resized)
        self.scene.bind("<Destroy>", lambda _event: self._later and self.root.after_cancel(self._later))

    def _resized(self, event) -> None:
        if (event.width, event.height) != self._size:
            self._size = (event.width, event.height)
            self._draw()

    def _report_scrolled(self, first, last) -> None:
        self._report_thumb.first, self._report_thumb.last = float(first), float(last)
        if self._report_shown_on_page:
            self._report_thumb.draw()

    def _arrow(self, step: int) -> str:
        if self.project and self.current_tab == "inspections":
            self._move_in_history(step)
        elif "page" in self.scene.areas:
            area = self.scene.areas["page"]
            area.scroll_to(area.offset + 60 * step)
        return "break"

    # ------------------------------------------------------------------ what there is to show

    def _usable(self, kind: str) -> bool:
        return kind in self._usable_files

    def _gather(self) -> tuple:
        """Read what the pages show, and return it so that a later read can tell whether anything changed."""
        self._recent = self.workspace.entries()
        self._usable_files = [kind for kind in ARTIFACT_KINDS if self.project and kind in self.project.artifacts
                              and can_reach(Path(self.project.artifacts[kind]["path"]))]
        reports = self.project.reports if self.project else []
        self._report_entries = list(reversed(reports))
        self._failed = self._failed_report()
        self._latest = self._load(reports[-1]["id"]) if reports else None
        self._answered = self.chat.now.answers.answered() if self.project else set()
        self._ai_changed = self._changes_in_words()
        self._ai_problem = ""
        try:
            self._ai = self.accounts.in_use()
        except OSError as exc:
            self._ai, self._ai_problem = None, _store_problem(exc)
        return self._recent, self._usable_files, self._failed, self._latest, self._answered, self._ai, self._ai_problem, self._ai_changed

    def _changes_in_words(self) -> str:
        """What an AI has changed in the source folder's copy, or nothing."""
        if not self.project or "source" not in self.project.artifacts:
            return ""
        try:
            return AiChanges(self.project.root, Path(self.project.artifacts["source"]["path"])).in_words()
        except ProjectError:
            return "something, but the record of it cannot be read"  # the button says what to do

    def _load(self, report: str) -> dict | str:
        """A saved result, or why it could not be read."""
        try:
            return self.store.load_result(self.project, report)
        except ProjectError as exc:
            return str(exc)

    def _failed_report(self) -> str | None:
        """The latest build or emulator test, if it failed."""
        for entry in reversed(self.project.reports if self.project else []):
            if entry.get("run_outcome"):
                try:
                    failed = ask_ai.failed_run(self.store.load_result(self.project, entry["id"]))
                except ProjectError:
                    return None
                return entry["id"] if failed else None
        return None

    def _next_step(self, failed: str | None) -> str:
        """Which tool to highlight."""
        if failed:
            return "help"
        if self._usable("vpk") and os.name == "nt":
            return "test"
        if self._usable("source"):
            path = self.project.artifacts["source"]["path"]
            checked = any(entry.get("kind") == "source" and not entry.get("run_outcome")
                          and entry.get("artifact_path") == path for entry in self.project.reports)
            return "build" if checked else "check"
        return "check" if self._usable("executable") or self._usable("vpk") else "add"

    # ------------------------------------------------------------------ drawing

    def _draw(self) -> None:
        """Draw the window as it now is. Tk puts the finished picture on the screen in one go."""
        scene = self.scene
        width, height = self._size
        if width <= SIDE or height <= FOOT:
            return
        scene.start()
        results = bool(self.project and self.current_tab == "inspections")
        self._report_shown_on_page = results and bool(self._report_entries)
        if not self._report_shown_on_page:
            scene.itemconfigure(self._report_item, state="hidden")
            scene.after_last = None
        chat = bool(self.project and self.current_tab == "chat")
        if not chat:
            self.chat.hide()
        self._draw_sidebar(height - FOOT)
        if not self.project:
            self._draw_start(width, height - FOOT)
        else:
            top = self._draw_header(width)
            with scene.group(order=2):
                if results:
                    self._draw_results(top + 18, width, height - FOOT)
                elif chat:
                    self.chat.draw(top + 18, width, height - FOOT, SIDE + EDGE, width - EDGE)
                else:
                    self._draw_tools(top, width, height - FOOT)
        self._draw_status(width, height)
        scene.finish()

    def _button(self, name: str, x: float, y: float, text: str, command, right: bool = False, enabled: bool = True,
                **options):
        """A button that works only while nothing is running. With `right`, `x` is its right edge."""
        if right:
            x -= self.scene.button_width(text, options.get("icon"))
        return self.scene.button(name, x, y, text, command, enabled=enabled and not self.busy, **options)

    def _draw_status(self, width: int, height: int) -> None:
        scene, top = self.scene, height - FOOT
        with scene.group("cover", order=4):
            scene.rect((0, top, width, height), T.WELL)
            if self.busy:
                scene.button("cancel", width - 16 - scene.button_width(self._cancel_text), top + (FOOT - scene.button_height()) / 2,
                             self._cancel_text, self._cancel_inspection, enabled=not self._canceling, back=T.WELL)
        self._draw_status_text()

    def _draw_status_text(self) -> None:
        scene = self.scene
        width, height = self._size
        scene.delete("status")
        room = width - 22 - (scene.button_width(self._cancel_text) + 30 if self.busy else 22)
        scene.text(22, height - FOOT + (FOOT - scene.line(T.FONT_SMALL)) / 2, scene.shorten(self.status, T.FONT_SMALL, room),
                   T.FONT_SMALL, T.TEXT if self.busy else T.MUTED, tags=("cover", "status"))

    def _draw_sidebar(self, bottom: int) -> None:
        scene = self.scene
        tall = scene.button_height()
        buttons = 22 + scene.line(T.FONT_BRAND) + 16
        heading = buttons + 2 * tall + 8 + 22
        top = heading + scene.line(T.FONT_SMALL) + 6
        foot = bottom - scene.line(T.FONT_SMALL) - 28 - tall - 4
        with scene.group(order=1):
            scene.rect((0, 0, SIDE, bottom), T.SIDEBAR)
            with scene.scrolling("projects", (0, top, SIDE - 4, foot), T.SIDEBAR) as area:
                y = self._draw_projects(top)
            area.finish(y, scene.offsets.get("projects", 0))
            current = [item["path"] for item in self._recent if self.project and Path(item["path"]) == self.project.root]
            if self._reveal_project and current:
                area.reveal(scene.targets[f"project:{current[0]}"])
        with scene.group("cover", order=0):
            scene.rect((0, 0, SIDE, top), T.SIDEBAR)
            scene.rect((0, foot, SIDE, bottom), T.SIDEBAR)
            scene.text(22, 22, "VitaForge", T.FONT_BRAND, T.ACCENT)
            self._button("new", 16, buttons, "New project", self._new_project, icon="plus-light", width=SIDE - 32,
                         back=T.SIDEBAR)
            self._button("open", 16, buttons + tall + 8, "Open project", self._open_project_dialog, icon="folder-light",
                         width=SIDE - 32, back=T.SIDEBAR)
            scene.text(22, heading, "Your projects", T.FONT_SMALL, T.MUTED)
            self._button("ai", 16, foot + 10, f"AI: {self._ai.name}" if self._ai else "Connect your own AI",
                         self._open_ai_settings, width=SIDE - 32, back=T.SIDEBAR)
            scene.text(22, foot + 10 + tall + 10, __version__.replace("-", " "), T.FONT_SMALL, T.MUTED)

    def _draw_projects(self, y: float) -> float:
        scene, left, right = self.scene, 12, SIDE - 20
        room = right - left - 22
        if not self._recent:
            return scene.text(22, y + 4, "Projects you make will be listed here.", T.FONT_SMALL, T.MUTED, room)
        for item in self._recent:
            name = item["name"] + ("" if item["exists"] else "  (missing)")
            path = scene.split_name(item["path"], T.FONT_SMALL, room)
            end = (y + 16 + scene.height_of(name, T.FONT_BUTTON, room) + scene.height_of(path, T.FONT_SMALL, room))
            if self.project and Path(item["path"]) == self.project.root:
                scene.rounded((left, y, right, end), T.SELECTED, T.SIDEBAR)
            below = scene.text(left + 11, y + 8, name, T.FONT_BUTTON, T.TEXT if item["exists"] else T.MUTED, room)
            scene.text(left + 11, below, path, T.FONT_SMALL, T.MUTED, room)
            scene.region(f"project:{item['path']}", name, (left, y, right, end),
                         lambda item=item: self._open_listed(item))
            y = end + 4
        return y

    def _draw_header(self, width: int) -> float:
        """The project's name and the tabs. Returns where the page below starts."""
        scene, x = self.scene, SIDE + EDGE
        with scene.group("cover", order=1):
            remove = width - EDGE - scene.button_width("Remove project")
            room = remove - x - 16
            y = 22 + scene.height_of(self.project.name, T.FONT_TITLE, room) + 14
            bottom = y + scene.line(T.FONT_BOLD) + 12
            scene.rect((SIDE, 0, width, bottom), T.BG)
            scene.text(x, 22, self.project.name, T.FONT_TITLE, width=room)
            scene.rect((x, bottom - 1, width - EDGE, bottom), T.BORDER)
            self._button("remove", remove, 20, "Remove project", self._remove_project, kind="ghost")
            results = f"Results ({len(self._report_entries)})" if self._report_entries else "Results"
            for key, label in (("overview", "Tools"), ("inspections", results), ("chat", "AI chat")):
                active = self.current_tab == key
                long = scene.width_of(label, T.FONT_BOLD) + 8
                scene.text(x + 4, y, label, T.FONT_BOLD, T.TEXT if active else T.MUTED)
                if active:
                    scene.rect((x, bottom - 4, x + long, bottom - 1), T.ACCENT)
                scene.region(f"tab:{key}", label, (x, y - 6, x + long, bottom), lambda key=key: self._switch_tab(key))
                x += long + 22
        return bottom

    def _draw_start(self, width: int, bottom: int) -> None:
        scene, x = self.scene, SIDE + 64
        room = width - x - 64
        with scene.scrolling("page", (SIDE, 0, width - 6, bottom), T.BG) as area:
            y = scene.text(x, 44, "Start with a game", T.FONT_START, width=room) + 8
            y = scene.text(x, y, "Make a project for the game you want on your Vita. It keeps the game's files and every "
                           "result together.", colour=T.MUTED, width=room) + 20
            first = self._button("start-new", x, y, "New project", self._new_project, kind="primary", icon="plus-dark")
            self._button("start-open", first.home[2] + 10, y, "Open project", self._open_project_dialog, icon="folder-light")
            y = first.home[3] + 32
            for icon, heading, detail in (
                ("check-accent", "Check", "See what might stop the game working. This only reads your files."),
                ("package-accent", "Build", "Make a Vita package from C or C++ source code. Needs VitaSDK on this PC."),
                ("vita-accent", "Test", "Run the package in the Vita3K emulator. Needs Windows and Vita3K."),
                ("chat-accent", "AI chat", "Ask an AI anything about your game or a result. Connect your own, or copy the question."),
            ):
                scene.icon(icon, x, y + 3)
                y = scene.text(x + 48, y, heading, T.FONT_SECTION)
                y = scene.text(x + 48, y, detail, colour=T.MUTED, width=room - 48) + 16
            y = scene.text(x, y + 10, "VitaForge cannot make a Vita game from a Windows program alone, and it does not "
                           "install anything. Many games with source code still need changes to it first.",
                           T.FONT_SMALL, T.WARNING, room)
        area.finish(y + 24, scene.offsets.get("page", 0))

    # ------------------------------------------------------------------ Tools

    def _draw_tools(self, top: float, width: int, bottom: int) -> None:
        scene, x, right = self.scene, SIDE + EDGE, width - EDGE
        with scene.scrolling("page", (SIDE, top, width - 6, bottom), T.BG) as area:
            step = self._next_step(self._failed)
            y = self._draw_tiles(x, top + 18, right, step)
            y = scene.text(x, y + 22, "Files", T.FONT_SECTION) + 8
            y = self._draw_files(x, y, right, step == "add")
            if self._ai_changed:
                see = self._button("changes", right, y + 10, "See AI changes", self._open_ai_changes, right=True)
                scene.text(x + 18, y + 10 + (scene.button_height() - scene.line(T.FONT)) / 2, scene.shorten(
                    f"Builds include an AI's changes to {self._ai_changed}.", T.FONT, see.home[0] - x - 30), T.FONT, T.WARNING)
                y = see.home[3]
            y = scene.text(x, y + 22, "Latest result", T.FONT_SECTION) + 8
            y = self._draw_latest(x, y, right)
        area.finish(y + 18, scene.offsets.get("page", 0))

    def _draw_tiles(self, x: float, y: float, right: float, step: str) -> float:
        scene, gap = self.scene, 12
        test = "Test in emulator" if os.name == "nt" else "Needs Windows"
        package = self._usable("vpk")
        tools = (
            ("check", "check-accent", "Check", "Look for problems in the files you added.",
             "Check files", "Needs a file", self._check_files, bool(self._usable_files)),
            ("build", "package-accent", "Build", "Make a Vita package from the source folder.",
             "Build package", "Needs source", self._open_build_dialog, self._usable("source")),
            ("test", "vita-accent", "Test", "Run the package in Vita3K on this PC.",
             test, test if package else "Needs a .vpk", self._open_test_dialog, package and os.name == "nt"),
            ("help", "chat-accent", "AI chat", "Ask an AI about this game or its latest result.",
             ("See the answer" if self._failed in self._answered else "Ask why it failed") if self._failed else "Open AI chat",
             "", lambda: self._open_ask_ai(self._failed), True),
        )
        wide = (right - x - 3 * gap) / 4
        room = wide - 30
        words = y + 15 + 30 + 8
        button = words + scene.line(T.FONT_SECTION) + 2 + 13 + max(
            scene.height_of(tool[3], T.FONT_SMALL, room) for tool in tools)
        end = button + scene.button_height() + 15
        for name, icon, heading, detail, label, missing, command, ready in tools:
            scene.rounded((x, y, x + wide, end), T.PANEL, T.BG, 12)
            scene.icon(icon, x + 15, y + 15)
            below = scene.text(x + 15, words, heading, T.FONT_SECTION) + 2
            scene.text(x + 15, below, detail, T.FONT_SMALL, T.MUTED, room)
            # A chat is fine while something runs.
            scene.button(name, x + 15, button, label if ready else missing, command, width=room,
                         enabled=ready and (name == "help" or not self.busy),
                         kind="primary" if step == name else "secondary", back=T.PANEL)
            x += wide + gap
        return end

    def _draw_files(self, x: float, y: float, right: float, highlight: bool) -> float:
        scene = self.scene
        rows = []
        for kind in ARTIFACT_KINDS:
            attachment = self.project.artifacts.get(kind)
            label = "Change" if attachment else FILE_CHOOSE[kind]
            room = right - 18 - scene.button_width(label) - 14 - (x + 208)
            if attachment:
                path = Path(attachment["path"])
                usable = self._usable(kind)
                lines = [(path.name or str(path), T.FONT, T.TEXT),
                         (str(path) if usable else f"No longer at {path}", T.FONT_SMALL, T.MUTED if usable else T.WARNING)]
            else:
                lines = [(FILE_EMPTY[kind], T.FONT_SMALL, T.MUTED)]
            lines = [(scene.split_name(text, font, room), font, colour) for text, font, colour in lines]
            tall = sum(scene.height_of(text, font, room) for text, font, _ in lines)
            rows.append((kind, label, lines, room, tall, max(tall + 16, scene.button_height() + 14)))
        end = y + 12 + sum(row[5] for row in rows)
        scene.rounded((x, y, right, end), T.PANEL, T.BG, 12)
        y += 6
        for index, (kind, label, lines, room, tall, height) in enumerate(rows):
            if index:
                scene.rect((x + 18, y, right - 18, y + 1), T.BORDER)
            middle = y + height / 2
            scene.icon(FILE_ICONS[kind], x + 20, middle - 10)
            scene.text(x + 52, middle - scene.line(T.FONT_BOLD) / 2, FILE_LABELS[kind], T.FONT_BOLD)
            at = middle - tall / 2
            for text, font, colour in lines:
                at = scene.text(x + 208, at, text, font, colour, room)
            self._button(f"choose:{kind}", right - 18, middle - scene.button_height() / 2, label,
                         lambda kind=kind: self._attach(kind), right=True, back=T.PANEL,
                         kind="primary" if highlight and kind == "source" else "secondary")
            y += height
        return end

    def _draw_latest(self, x: float, y: float, right: float) -> float:
        scene, result = self.scene, self._latest
        room = right - x - 36
        if result is None:
            lines = [("Nothing yet. Add the game's files above, then check them.", T.FONT, T.MUTED, 0)]
        else:
            room -= scene.button_width("See results") + 12
            if isinstance(result, str):
                lines = [(f"The saved result could not be loaded: {result}", T.FONT, T.BLOCKER, 0)]
            else:
                headline, colour = self._headline(result)
                blockers = [str(item)[:300] for item in result.get("blockers", [])]
                lines = [(headline, T.FONT_BOLD, colour, 0), (self._about(result), T.FONT_SMALL, T.MUTED, 0),
                         *((item, T.FONT, T.TEXT, 6) for item in blockers[:2])]
                if len(blockers) > 2:
                    lines.append((f"{len(blockers) - 2} more in Results.", T.FONT_SMALL, T.MUTED, 6))
        end = y + 28 + sum(space + scene.height_of(text, font, room) for text, font, _, space in lines)
        scene.rounded((x, y, right, end), T.PANEL, T.BG, 12)
        at = y + 14
        for text, font, colour, space in lines:
            at = scene.text(x + 18, at + space, text, font, colour, room)
        if result is not None:
            scene.button("see", right - 12 - scene.button_width("See results"), (y + end - scene.button_height()) / 2,
                         "See results", lambda: self._switch_tab("inspections"), kind="ghost", back=T.PANEL)
        return end

    @staticmethod
    def _headline(result: dict) -> tuple[str, str]:
        """How it went, in a few words, and the colour to say it in."""
        run = InspectionService._outcome_label(result).get("run_outcome")
        if run:
            return RUN_HEADLINES.get(run, run), T.SUCCESS if run in GOOD_OUTCOMES else T.BLOCKER
        if result.get("status") == "error":
            return "The check could not finish", T.BLOCKER
        warnings = sum(1 for item in result.get("findings", []) if item.get("severity") == "warning")
        return _outcome(len(result.get("blockers", [])), warnings)

    @staticmethod
    def _about(result: dict) -> str:
        return (f"{title_of(result)} of {result.get('artifact', {}).get('name', 'unknown')}  ·  "
                f"{_when(result.get('created_at', ''))}")

    # ------------------------------------------------------------------ Results

    def _draw_results(self, top: float, width: int, bottom: int) -> None:
        scene, x, right = self.scene, SIDE + EDGE, width - EDGE
        if not self._report_entries:
            text = "No results yet. Open Tools, add the game's files and check them."
            end = top + 28 + scene.height_of(text, T.FONT, right - x - 36)
            scene.rounded((x, top, right, end), T.PANEL, T.BG, 12)
            scene.text(x + 18, top + 14, text, colour=T.MUTED, width=right - x - 36)
            self._button("recover", x, end + 10, "Recover a result", self._recover_snapshot, kind="ghost")
            return
        self._draw_history(x, top, x + 214, bottom)
        x += 234
        result = self._result
        y = top
        if isinstance(result, dict):
            again, ready = self._again(result)
            button = self._button("again", right, y, again, self._run_again, right=True, enabled=ready)
            # Saving a copy is fine while something runs.
            save = "Save report"
            left = button.home[0] - 8 - scene.button_width(save)
            scene.button("save", left, y, save, self._choose_export)
            if not ask_ai.failed_run(result):
                left = scene.button("ask", left - 8 - scene.button_width("Ask an AI"), y, "Ask an AI", self._open_ask_ai).home[0]
            headline, colour = self._headline(result)
            y = scene.text(x, y - 3, headline, T.FONT_HEADLINE, colour, left - 12 - x)
            y = max(scene.text(x, y, self._about(result), T.FONT_SMALL, T.MUTED, left - 12 - x), button.home[3]) + 12
            if ask_ai.failed_run(result):
                y = self._draw_problem(result, x, y, right, bottom)
        else:
            y = scene.text(x, y, "This result could not be loaded", T.FONT_HEADLINE, T.BLOCKER, right - x) + 12
        box = (x, y, right, bottom - 18)
        scene.rounded(box, T.PANEL, T.BG, 12)
        scene.coords(self._report_item, x + 6, y + 8)
        scene.itemconfigure(self._report_item, width=right - x - 12 - THUMB - 4, height=max(1, bottom - 18 - y - 16),
                            state="normal")
        scene.after_last = self._report_text
        self._report_thumb.box = (right - 6 - THUMB, y + 8, right - 6, bottom - 26)
        self._report_thumb.draw()

    def _draw_problem(self, result: dict, x: float, y: float, right: float, bottom: float) -> float:
        """For a failed build or test: what went wrong, and the way to get help with it."""
        scene, room = self.scene, right - x - 36
        blockers = [str(item) for item in result.get("blockers", [])]
        lines = [("What went wrong", T.FONT_BOLD, T.TEXT, 0)]
        lines += [(item if len(item) <= 240 else item[:239] + "…", T.FONT_MONO, T.TEXT, 4) for item in blockers[:2]]
        if len(blockers) > 2:
            lines.append((f"{len(blockers) - 2} more below.", T.FONT_SMALL, T.MUTED, 0))
        lines += [(f"Likely cause: {finding.get('message', '')}", T.FONT_SMALL, T.MUTED, 6)
                  for finding in result.get("findings", []) if finding.get("category") == "Likely cause"][:1]
        answered = self.selected_report in self._answered
        label = "See the answer" if answered else "Ask an AI"
        fix = "Try to fix it" if self._can_fix(result) else ""
        words = right - 18 - scene.button_width(label, "chat-dark") - 14 - (x + 18) - (scene.button_width(fix) + 8 if fix else 0)
        offer = ("You asked an AI about this problem. Read its answer again, or reply to it." if answered else
                 "Read what is wrong and what to change, or let it try to change a copy of the game's code." if fix and self._ai else
                 "Opens the AI chat with a question about this problem. "
                 + ("Nothing is sent until you press Send." if self._ai else "Connect your own AI, or copy it into any."))
        tall = 24 + scene.line(T.FONT_BOLD) + scene.height_of(offer, T.FONT_SMALL, words)

        def height():
            return 24 + sum(space + scene.height_of(text, font, room) for text, font, _, space in lines)
        while len(lines) > 2 and y + height() + tall + 20 + 130 > bottom:  # leave room to read the report
            lines.pop()
        end = y + height()
        scene.rounded((x, y, right, end), T.PANEL, T.BG, 12)
        at = y + 12
        for text, font, colour, space in lines:
            at = scene.text(x + 18, at + space, text, font, colour, room)
        y = end + 10
        scene.rounded((x, y, right, y + tall), T.ACCENT_DIM, T.BG, 12)
        at = scene.text(x + 18, y + 12, "Stuck? Ask an AI", T.FONT_BOLD)
        scene.text(x + 18, at, offer, T.FONT_SMALL, width=words)
        ask = scene.button("ask", right - 18 - scene.button_width(label, "chat-dark"), y + (tall - scene.button_height()) / 2,
                           label, self._open_ask_ai, kind="primary", icon="chat-dark", back=T.ACCENT_DIM)
        if fix:
            self._button("fix", ask.home[0] - 8, ask.home[1], fix, self._open_fix, right=True, back=T.ACCENT_DIM)
        return y + tall + 10

    def _draw_history(self, x: float, top: float, right: float, bottom: float) -> None:
        scene = self.scene
        foot = bottom - 18 - scene.button_height() - 8
        room = right - x - 12 - THUMB - 10
        with scene.scrolling("history", (x, top, right, foot), T.BG) as area:
            y = top
            for entry in self._report_entries:
                title, outcome, colour = self._history_label(entry)
                name = scene.split_name(str(entry.get("artifact_name", "")), T.FONT_SMALL, room)
                lines = ((title, T.FONT_BUTTON, T.TEXT), (outcome, T.FONT_SMALL, colour),
                         (name, T.FONT_SMALL, T.MUTED), (_when(entry.get("created_at", "")), T.FONT_SMALL, T.MUTED))
                end = y + 16 + sum(scene.height_of(text, font, room) for text, font, _ in lines)
                box = (x, y, right - THUMB - 4, end)
                if entry["id"] == self.selected_report:
                    scene.rounded(box, T.SELECTED, T.BG)
                at = y + 8
                for text, font, shade in lines:
                    at = scene.text(x + 12, at, text, font, shade, room)
                scene.region(f"history:{entry['id']}", title, box, lambda report=entry["id"]: self._select_report(report))
                y = end + 2
        area.finish(y, scene.offsets.get("history", 0))
        with scene.group("cover"):
            scene.rect((x, foot, right, bottom), T.BG)
            self._button("recover", x, foot + 8, "Recover a result", self._recover_snapshot, kind="ghost")

    @staticmethod
    def _history_label(entry: dict) -> tuple[str, str, str]:
        """An entry's title, its outcome and the colour of that outcome."""
        title = str(entry.get("run_title") or CHECK_TITLES.get(entry.get("kind"), "Check"))
        run = entry.get("run_outcome")
        if run:
            return title, str(run), T.SUCCESS if run in GOOD_OUTCOMES else T.BLOCKER
        if entry.get("status") == "error":
            return title, "Could not finish", T.BLOCKER
        return title, *_outcome(entry.get("blocker_count", 0), entry.get("warning_count", 0))

    @staticmethod
    def _configure_report_tags(text: tk.Text) -> None:
        text.tag_configure("section", font=T.FONT_SECTION, foreground=T.TEXT, spacing1=14, spacing3=5)
        text.tag_configure("body", font=T.FONT, foreground=T.TEXT, spacing3=2)
        text.tag_configure("strong", font=T.FONT_BOLD, foreground=T.TEXT, spacing1=6, spacing3=1)
        text.tag_configure("muted", font=T.FONT_SMALL, foreground=T.MUTED, spacing3=2)
        text.tag_configure("mono", font=T.FONT_MONO, foreground=T.TEXT, lmargin1=12, lmargin2=12, spacing3=1)
        for name, colour in {**T.SEVERITY_COLOURS, **T.LEVEL_COLOURS}.items():
            text.tag_configure(name, font=T.FONT_BOLD, foreground=colour, spacing1=6, spacing3=1)

    def _fill_report(self) -> None:
        """Put the selected result in the text box, unless it is there already."""
        ids = [entry["id"] for entry in self._report_entries]
        if not ids:
            self._result, self._report_filled = None, None
            return
        if self.selected_report not in ids:
            self.selected_report = ids[0]
        wanted = (str(self.project.root), self.selected_report)
        if self._report_filled == wanted:
            return
        self._result = self._load(self.selected_report)
        self._report_filled = wanted
        text = self._report_text
        text.config(state="normal")
        text.delete("1.0", "end")
        if isinstance(self._result, dict):
            self._write_report(text, self._result)
        else:
            text.insert("end", self._result + "\n", "blocker")
        text.config(state="disabled")
        text.yview_moveto(0)

    def _write_report(self, text: tk.Text, result: dict) -> None:
        text.insert("end", "Summary\n", "section")
        text.insert("end", str(result.get("summary", "")) + "\n", "body")
        if result.get("status") == "error" and result.get("error"):
            text.insert("end", f"\n{result['error']}\n", "blocker")
        self._insert_screenshots(text, result)

        text.insert("end", "What was found\n", "section")
        findings = result.get("findings", [])
        if not findings:
            text.insert("end", "No findings were recorded.\n", "muted")
        for finding in findings:
            severity = finding.get("severity", "info")
            tag = severity if severity in T.SEVERITY_COLOURS else "info"
            label = SEVERITY_LABELS.get(severity, str(severity).upper())
            text.insert("end", f"{label.capitalize()}: ", tag)
            text.insert("end", f"{finding.get('category', 'Finding')}\n", "strong")
            text.insert("end", f"{finding.get('message', '')}\n\n", "body")

        text.insert("end", "What VitaForge can do with this\n", "section")
        text.insert("end", CAPABILITY_KEY + "\n", "muted")
        capabilities = result.get("capabilities", [])
        if not capabilities:
            text.insert("end", "No capability assessment was recorded.\n", "muted")
        for capability in capabilities:
            level = capability.get("level", "unknown")
            tag = level if level in T.LEVEL_COLOURS else "unknown"
            label = LEVEL_LABELS.get(level, str(level).upper())
            text.insert("end", f"{label.capitalize()}: ", tag)
            text.insert("end", f"{capability.get('name', 'Capability')}\n", "strong")
            text.insert("end", f"{capability.get('detail', '')}\n\n", "body")

        text.insert("end", "Details\n", "section")
        text.insert("end", f"{result.get('artifact', {}).get('path', '')}\n{result.get('created_at', '')}\n", "muted")
        text.insert("end", str(result.get("details_text", "")) + "\n", "mono")

        text.insert("end", "Limitations\n", "section")
        limitations = result.get("limitations", [])
        if not limitations:
            text.insert("end", "None recorded.\n", "muted")
        for item in limitations:
            text.insert("end", f"• {item}\n", "muted")
