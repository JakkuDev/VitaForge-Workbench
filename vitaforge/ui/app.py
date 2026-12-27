"""Tkinter workbench UI. All inspection work is delegated to vitaforge.core services."""
from __future__ import annotations

import json
import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

from ..ai.accounts import Accounts
from ..ai.fixer import Fixer
from ..builder.command import wsl_distribution
from ..core import ask_ai, controls, emulator, packaging, port_draft, removal
from ..core.ai_changes import AiChanges
from ..core.projects import (
    Project,
    ProjectChanged,
    ProjectError,
    ProjectStore,
    Workspace,
    can_reach,
    default_config_dir,
    describe_error,
    suggest_folder_name,
    validate_project_name,
)
from ..core.job_folder import remove_abandoned
from ..core.reports import render_markdown, render_text
from ..core.service import InspectionService, artifact_metadata
from ..emu import vita3k_win32
from .inspection_job import BuildJob, EmulatorJob, InspectionJob
from .ask_ai import ConnectDialog
from .chat import MEANS, WHY, Chat
from .controls import ControlsDialog
from .fix_ai import FixDialog
from .remove import RemoveDialog
from . import theme as T
from .pages import FILE_NAMES, Pages, title_of
from .widgets import make_button, show_dialog


class VitaForgeApp(Pages):
    def __init__(self, root: tk.Tk):
        self.root = root
        self.store = ProjectStore()
        self.workspace = Workspace()
        self.inspections = InspectionService(self.store)
        self.project: Project | None = None
        self.current_tab = "overview"
        self.selected_report: str | None = None
        self.busy = False
        self._job: InspectionJob | None = None
        self._closing = False
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.status = "Ready"
        self._cancel_text = "Cancel check"
        self._canceling = False
        self._result: dict | str | None = None
        self._report_filled: tuple | None = None
        self._report_shown_on_page = False
        self._report_images: list[tk.PhotoImage] = []
        self._later: str | None = None
        self._reveal_project = True  # scroll the list to the open project when it is next drawn
        self._test_steps = emulator.DEFAULT_STEPS
        self.accounts = Accounts()
        self._after_build = None  # called once with (result, log, problem) when a build ends
        self._question_dialog: tk.Toplevel | None = None
        self._question_asked: int | None = None

        self.root.title("VitaForge")
        self.root.geometry("1240x820")
        self.root.minsize(1040, 700)
        self.root.configure(bg=T.BG)
        self._load_initial_project()
        self._build_shell()
        self.chat = Chat(self)
        self.chat.open_project()
        self._refresh()

    # ------------------------------------------------------------------ keeping the window up to date

    def _refresh(self) -> None:
        """Something may have changed: read it again, then draw it."""
        self.root.title(f"VitaForge — {self.project.name}" if self.project else "VitaForge")
        self._seen = self._gather()
        self._show()

    def _show(self) -> None:
        if self.project and self.current_tab == "inspections":
            self._fill_report()
        self._draw()
        self.scene.update_idletasks()
        if self._later:
            self.root.after_cancel(self._later)
        self._later = self.root.after(150, self._catch_up)

    def _catch_up(self) -> None:
        """Once the page is on the screen: have the report ready for Results, and notice files that have moved."""
        self._later, self._reveal_project = None, False
        if not self.project:
            return
        seen, self._seen = self._seen, self._gather()
        if self._seen != seen:
            self._show()
        elif self.current_tab != "inspections":
            self._fill_report()

    def _switch_tab(self, tab: str) -> None:
        self.current_tab = tab
        self._show()
        if tab == "chat" and self.project:
            self.chat.entry.focus_set()
        elif self.root.focus_get() in (self.chat.entry, self.chat.talk):
            self.scene.focus_set()

    def _set_busy(self, busy: bool, message: str | None = None) -> None:
        self.busy, self._canceling = busy, False
        if not busy:
            self._cancel_text = "Cancel check"
        if message is not None:
            self.status = message
        self._draw()

    def _set_status(self, text: str) -> None:
        if text != self.status:
            self.status = text
            self._draw_status_text()

    # ------------------------------------------------------------------ project lifecycle

    def _load_initial_project(self) -> None:
        for entry in sorted(self.workspace.entries(), key=lambda entry: entry["opened_at"], reverse=True):
            if not entry["exists"]:
                continue
            try:
                self.project = self.store.open(entry["path"])
                self.selected_report = self.project.reports[-1]["id"] if self.project.reports else None
                return
            except ProjectError:
                continue
        self.project = None

    def _open_project_path(self, folder: Path) -> None:
        if self.busy:
            self._set_status("Wait for the current run to finish before switching projects.")
            return
        try:
            project = self.store.open(folder)
        except ProjectError as exc:
            messagebox.showerror("Could not open project", str(exc), parent=self.root)
            self._set_status("Could not open that project folder.")
            return
        self._activate_project(project, f"Opened project: {project.name}")

    def _activate_project(self, project: Project, status: str) -> None:
        self.project = project
        self._reveal_project = True
        self.current_tab = "overview"
        self.chat.open_project()
        self.selected_report = project.reports[-1]["id"] if project.reports else None
        for area in ("page", "history"):
            self.scene.offsets.pop(area, None)
        try:
            self.workspace.remember(project)
        except OSError:
            pass
        self._set_status(status)
        self._refresh()

    def _new_project(self) -> None:
        if self.busy:
            return
        name = simpledialog.askstring("New project", "Project name:", parent=self.root)
        if name is None:
            return
        try:
            name = validate_project_name(name)
        except ProjectError as exc:
            messagebox.showerror("Invalid project name", str(exc), parent=self.root)
            return
        parent = filedialog.askdirectory(parent=self.root, title="Choose where to create the project folder")
        if not parent:
            return
        target = Path(parent) / suggest_folder_name(name)
        if target.exists() and (target / ".vitaforge" / "project.json").exists():
            messagebox.showerror(
                "Project already exists",
                "A VitaForge project already exists at that location. Use Open project to open it.",
                parent=self.root,
            )
            return
        try:
            project = self.store.create(target, name)
        except ProjectError as exc:
            messagebox.showerror("Could not create project", str(exc), parent=self.root)
            return
        self._activate_project(project, f"Created project: {project.name}")

    def _open_project_dialog(self) -> None:
        if self.busy:
            return
        folder = filedialog.askdirectory(parent=self.root, title="Open VitaForge project folder")
        if folder:
            self._open_project_path(Path(folder))

    def _open_listed(self, item: dict) -> None:
        """Open a project from the list. One that cannot be opened can at least be taken off it."""
        folder = Path(item["path"])
        if self.busy:
            self._open_project_path(folder)  # says why not
            return
        try:
            project = self.store.open(folder)
        except ProjectError as exc:
            self._ask_to_remove(item["name"], folder, None, str(exc))
            return
        self._activate_project(project, f"Opened project: {project.name}")

    def _remove_project(self) -> None:
        if self.busy or not self.project:
            return
        shown = self.project
        try:
            project = self.store.open(shown.root)
            if project.id != shown.id:
                raise ProjectChanged("Another project is now in this folder.")
        except ProjectError as exc:
            self._ask_to_remove(shown.name, shown.root, None, str(exc))
            return
        self._ask_to_remove(project.name, project.root, project)

    def _ask_to_remove(self, name: str, folder: Path, project: Project | None, problem: str = "") -> None:
        """`project` is None if it cannot be opened, for the reason in `problem`. Its files are then left alone."""
        going, game = None, None
        if project:
            game = next((Path(project.artifacts[kind]["path"]) for kind in ("source", "executable")
                         if kind in project.artifacts), None)
            try:
                if removal.has_recycle_bin(folder):
                    going = removal.plan(project)
                else:
                    problem = ("Its files stay where they are: VitaForge only deletes files it can put in the Windows "
                               "Recycle Bin, and this folder's drive has none. You can delete the folder yourself.")
            except ProjectError as exc:
                problem = str(exc)
            if going and not going.going:
                going, problem = None, "Its files stay where they are."
        elif not can_reach(folder):
            problem = ("Its folder can't be found, so there are no files to delete. If it is on a drive that is not "
                       "connected, you can cancel, connect the drive and open the project again.")
        else:
            problem = f"The project can't be opened, so its files stay where they are. {problem}"

        def forget(files_went: bool) -> None:
            try:
                self.workspace.forget(folder)
            except (OSError, ProjectError) as exc:
                messagebox.showerror("Could not remove the project", describe_error(exc), parent=self.root)
                self._refresh()
                return
            if self.project and self.project.root == folder:
                self.selected_report, self.current_tab, self._reveal_project = None, "overview", True
                for area in ("page", "history"):
                    self.scene.offsets.pop(area, None)
                self._load_initial_project()
                self.chat.open_project()
            if files_went:
                self.chat.forget(folder)
            self.status = f"Removed {name}. " + ("Its files are in the Recycle Bin." if files_went
                                                 else "No files were deleted.")
            self._refresh()

        self._remove_dialog = RemoveDialog(
            self.root, name, folder, going, problem, game,
            lambda window: removal.remove_files(self.store, going, window), forget, self._refresh)

    def _reload_project(self) -> bool:
        """Read this project again, because another window may have changed it."""
        try:
            self.project = self.store.open(self.project.root)
        except ProjectError:
            return False
        return True

    def _explain_change(self, title: str, message: str) -> None:
        if self._reload_project():
            advice = "This window now shows the current project. Check the file, then try again."
        else:
            advice = "The project could not be read again. Open it again with Open project."
        self._refresh()
        self._set_status(title + ".")
        messagebox.showerror(title, f"{message}\n\n{advice}", parent=self.root)

    def _attachment_is_current(self, kind: str) -> bool:
        """Before a run, make sure it would use the attachment this window shows."""
        shown = self.project
        try:
            current = self.store.open(shown.root)
        except ProjectError as exc:
            messagebox.showerror("Could not read the project", str(exc), parent=self.root)
            return False
        if current.id == shown.id and current.artifacts.get(kind) == shown.artifacts.get(kind):
            return True
        self._explain_change("The project has changed", f"The {FILE_NAMES[kind]} was changed "
                             "outside this window, so nothing was started.")
        return False

    def _attach(self, kind: str) -> None:
        if self.busy or not self.project:
            return
        if kind == "source":
            selected = filedialog.askdirectory(parent=self.root, title="Choose C/C++ source folder")
        elif kind == "executable":
            selected = filedialog.askopenfilename(
                parent=self.root, title="Choose Windows program",
                filetypes=[("Windows executables", "*.exe *.dll"), ("All files", "*.*")],
            )
        else:
            selected = filedialog.askopenfilename(
                parent=self.root, title="Choose Vita package",
                filetypes=[("PS Vita packages", "*.vpk"), ("All files", "*.*")],
            )
        if not selected:
            return
        try:
            self.store.attach(self.project, kind, selected)
        except ProjectChanged as exc:
            self._explain_change("Could not add that file", str(exc))
            return
        except (ProjectError, OSError) as exc:
            messagebox.showerror("Could not add that file", str(exc), parent=self.root)
            return
        artifact = self.project.artifacts[kind]
        self._set_status(f"Added {FILE_NAMES[kind]}: {artifact['path']}")
        self._refresh()

    # ------------------------------------------------------------------ actions on the pages

    def _popup(self, name: str, items: list[tuple]) -> None:
        """A menu under the button called `name`."""
        menu = tk.Menu(self.root, tearoff=0, bg=T.PANEL_ALT, fg=T.TEXT, activebackground=T.ACCENT,
                       activeforeground=T.ACCENT_TEXT, font=T.FONT, bd=0, relief="flat")
        for label, command in items:
            menu.add_command(label=label, command=command)
        x, _, _, y = self.scene.targets[name].box
        try:
            menu.tk_popup(self.scene.winfo_rootx() + x, self.scene.winfo_rooty() + y + 4)
        finally:
            menu.grab_release()

    def _check_files(self) -> None:
        """Check the one file there is, or ask which."""
        kinds = list(self._usable_files)
        if len(kinds) == 1:
            self._start_inspection(kinds[0])
        elif kinds:
            self._popup("check", [(f"Check {FILE_NAMES[kind]}", lambda k=kind: self._start_inspection(k)) for kind in kinds])

    def _choose_export(self) -> None:
        self._popup("save", [
            ("As text", lambda: self._export_report("text")),
            ("As Markdown", lambda: self._export_report("markdown")),
            ("As JSON, for other programs", lambda: self._export_report("json"))])

    def _select_report(self, report: str) -> None:
        self.selected_report = report
        self._show()

    def _move_in_history(self, step: int) -> None:
        ids = [entry["id"] for entry in self._report_entries]
        if self.selected_report in ids and 0 <= ids.index(self.selected_report) + step < len(ids):
            self._select_report(ids[ids.index(self.selected_report) + step])
            self.scene.areas["history"].reveal(self.scene.targets[f"history:{self.selected_report}"])

    def _open_ask_ai(self, report: str | None = None) -> None:
        """The chat, about a result if there is one."""
        if not self.project:
            return
        report = report or (self.selected_report if self.current_tab == "inspections" else None)
        in_log = report and self.chat.ask_about(report, WHY if self._failed_result(report) else MEANS)
        self._switch_tab("chat")
        if in_log:
            self.chat.show_log(report)

    def _failed_result(self, report: str) -> bool:
        result = self._load(report)
        return isinstance(result, dict) and bool(ask_ai.failed_run(result))

    def _can_fix(self, result: object) -> bool:
        """Whether an AI may try to fix this: the latest build, if it failed in the code of the source folder."""
        return (isinstance(result, dict) and result.get("id") == self._failed and self._usable("source")
                and ask_ai.failed_run(result) == "package-build"
                and result["data"].get("outcome", {}).get("stage") != "setup"
                and not result["data"].get("outcome", {}).get("ai_stopped")  # nothing about that build is sent
                and result["artifact"]["path"] == self.project.artifacts["source"]["path"])

    def _open_fix(self, report: str | None = None) -> None:
        """The window in which an AI tries to fix the failed build `report`."""
        report = report or self.selected_report
        if self.busy or not self.project or not report or not self._attachment_is_current("source"):
            return
        try:
            result = self.store.load_result(self.project, report)
            if not self._can_fix(result):
                return
            changes = AiChanges(self.project.root, Path(self.project.artifacts["source"]["path"]))
            fixer = Fixer(changes, result, ask_ai.read_log(self._report_folder(report), "package-build"),
                          self.chat.now.answers.advice(report))
        except (ProjectError, OSError) as exc:
            messagebox.showerror("Could not start", str(exc), parent=self.root)
            return
        self._fix_dialog = FixDialog(self, self.accounts, changes, fixer, self.project.state_dir / "ai-fixes" / f"{report}.txt")

    def _open_ai_changes(self) -> None:
        if self.busy or not self.project or "source" not in self.project.artifacts:
            return
        try:
            changes = AiChanges(self.project.root, Path(self.project.artifacts["source"]["path"]))
        except ProjectError as exc:
            messagebox.showerror("Could not read the changes", str(exc), parent=self.root)
            return
        self._fix_dialog = FixDialog(self, self.accounts, changes, None)

    def _report_folder(self, report: str) -> Path:
        return self.store.report_paths(self.project, report)["result_json"].parent

    def _open_ai_settings(self) -> None:
        self._connect_dialog = ConnectDialog(self.root, self.accounts, self._refresh)

    @staticmethod
    def _run_type(result: dict) -> str:
        data = result.get("data")
        kind = data.get("type") if isinstance(data, dict) else None
        return kind if kind in ("package-build", "emulator-test") else "check"

    def _again(self, result: dict) -> tuple[str, bool]:
        """What the button that repeats this run says, and whether it can be used."""
        label = {"package-build": "Build again", "emulator-test": "Test again"}.get(self._run_type(result), "Check again")
        return label, self._usable(result.get("kind")) and (label != "Test again" or os.name == "nt")

    def _run_again(self) -> None:
        if not isinstance(self._result, dict):
            return
        run = self._run_type(self._result)
        if run == "package-build":
            self._open_build_dialog()
        elif run == "emulator-test":
            self._open_test_dialog()
        else:
            self._start_inspection(self._result["kind"])

    def _export_report(self, fmt: str) -> None:
        if not self.project or not self.selected_report:
            return
        try:
            result = self.store.load_result(self.project, self.selected_report)
        except ProjectError as exc:
            messagebox.showerror("Could not export report", str(exc), parent=self.root)
            return
        if fmt == "json":
            body, extension, label = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n", ".json", "JSON report"
        elif fmt == "markdown":
            body, extension, label = render_markdown(result), ".md", "Markdown report"
        else:
            body, extension, label = render_text(result), ".txt", "Text report"
        default_name = f"{suggest_folder_name(self.project.name)}-{result.get('kind', 'inspection')}-{self.selected_report}{extension}"
        target = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=extension, initialfile=default_name,
            filetypes=[(label, f"*{extension}"), ("All files", "*.*")],
        )
        if not target:
            return
        try:
            Path(target).write_text(body, encoding="utf-8", newline="\n")
        except OSError as exc:
            messagebox.showerror("Could not export report", str(exc), parent=self.root)
            return
        self._set_status(f"Exported {label.lower()}: {target}")

    # ------------------------------------------------------------------ inspection jobs

    def _recover_snapshot(self) -> None:
        if self.busy or not self.project:
            return
        selection = filedialog.askdirectory(
            parent=self.root, title="Choose the saved result's folder",
            initialdir=self.project.reports_dir,
        )
        if not selection:
            return
        try:
            result = self.inspections.recover_snapshot(self.project, Path(selection))
        except ProjectChanged as exc:
            self._explain_change("Could not recover that result", str(exc))
            return
        except (ProjectError, OSError) as exc:
            messagebox.showerror("Could not recover that result", str(exc), parent=self.root)
            return
        self.selected_report = result["id"]
        self._set_status("The result is back in this project.")
        self._refresh()

    def _start_inspection(self, kind: str) -> None:
        if self.busy or not self.project or kind not in self.project.artifacts:
            return
        if not self._attachment_is_current(kind):
            return
        project = self.project
        artifact_name = Path(project.artifacts[kind]["path"]).name
        try:
            self._job = InspectionJob(project.root, kind)
        except OSError as exc:
            messagebox.showerror("Could not start the check", str(exc), parent=self.root)
            return
        self._set_busy(True, f"Checking {artifact_name}…")
        self.root.after(80, lambda: self._poll_task(project))

    # ------------------------------------------------------------------ emulator test

    @staticmethod
    def _verdict(result: dict) -> str | None:
        data = result.get("data")
        verdict = data.get("verdict") if isinstance(data, dict) and data.get("type") == "emulator-test" else None
        return verdict if verdict in emulator.VERDICTS else None

    def _insert_screenshots(self, text: tk.Text, result: dict) -> None:
        self._report_images = []
        if not self._verdict(result) or not self.project:
            return
        try:
            folder = self.store.report_paths(self.project, result["id"])["result_json"].parent
            shots = result["data"]["observations"]["shots"]
            names = [shot["name"] for shot in shots if re.fullmatch(r"shot-\d\d\.png", shot["name"])]
        except (ProjectError, KeyError, TypeError):
            return
        text.insert("end", "Screenshots\n", "section")
        if not names:
            text.insert("end", "No screenshots were taken.\n", "muted")
        for name in names:
            path = folder / name
            text.insert("end", f"{name}\n", "muted")
            try:
                if path.is_symlink() or path.stat().st_size > 16 * 1024 * 1024:
                    raise OSError("unsupported screenshot")
                image = tk.PhotoImage(master=self.root, file=str(path))
            except (OSError, tk.TclError):
                text.insert("end", "This screenshot could not be shown.\n", "muted")
                continue
            shrink = max(1, -(-image.width() // 600))
            self._report_images.append(image.subsample(shrink))
            text.image_create("end", image=self._report_images[-1], padx=4, pady=4)
            text.insert("end", "\n")

    def _open_test_dialog(self) -> None:
        if self.busy or not self.project or "vpk" not in self.project.artifacts:
            return
        if not self._attachment_is_current("vpk"):
            return
        project = self.project
        try:
            package = emulator.package_identity(Path(project.artifacts["vpk"]["path"]))
        except ProjectError as exc:
            messagebox.showerror("Cannot test this package", str(exc), parent=self.root)
            return
        config_dir = default_config_dir()

        dialog = tk.Toplevel(self.root, bg=T.PANEL)
        dialog.withdraw()
        dialog.title("Test in emulator")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        body = tk.Frame(dialog, bg=T.PANEL)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        def label(content, font=T.FONT, colour=T.TEXT, **pack):
            widget = tk.Label(body, text=content, font=font, bg=T.PANEL, fg=colour, justify="left",
                              anchor="w", wraplength=560)
            widget.pack(fill="x", **pack)
            return widget

        label(f"{package['title'] or 'Package'} ({package['title_id']})", font=T.FONT_SECTION)
        label("This runs the package in Vita3K on this PC. It installs it, replacing any installed copy of "
              f"{package['title_id']}, presses the buttons below on a timer, then closes Vita3K.", pady=(8, 0))
        label(f"A game may change its save files. {emulator.FIXED_PATHS} Only test packages you built or trust.",
              colour=T.WARNING, pady=(8, 0))
        installed = label("", colour=T.WARNING)
        location = label("", font=T.FONT_SMALL, colour=T.MUTED, pady=(10, 0))

        def show_location():
            exe = vita3k_win32.find_vita3k(config_dir)
            location.config(text=f"Vita3K: {exe}" if exe else "Vita3K was not found. Choose Vita3K.exe.")
            notice = emulator.install_notice(
                package["title_id"], *vita3k_win32.installed_copy(exe, package["title_id"])) if exe else None
            installed.config(text=notice or "")
            if notice:
                installed.pack_configure(pady=(8, 0))

        def choose():
            chosen = filedialog.askopenfilename(
                parent=dialog, title="Choose Vita3K.exe", filetypes=[("Vita3K", "Vita3K.exe")])
            if chosen:
                try:
                    vita3k_win32.save_emulator(config_dir, chosen)
                except OSError as exc:
                    problem.config(text=f"Could not remember that location: {exc}")
                show_location()

        make_button(body, "Choose Vita3K…", choose, kind="ghost").pack(anchor="w")
        steps = tk.Text(body, height=12, width=68, highlightthickness=0, bg=T.WELL, fg=T.TEXT, insertbackground=T.TEXT,
                        font=T.FONT_MONO, relief="flat", padx=10, pady=8, undo=True)
        steps.pack(fill="x", pady=(8, 0))
        steps.insert("1.0", self._test_steps)
        problem = label("", colour=T.BLOCKER, pady=(6, 0))

        def start():
            content = steps.get("1.0", "end-1c")
            try:
                parsed = emulator.parse_steps(content)
            except ProjectError as exc:
                problem.config(text=str(exc))
                return
            if not vita3k_win32.find_vita3k(config_dir):
                problem.config(text="Choose Vita3K.exe first.")
                return
            self._test_steps = content
            dialog.destroy()
            self._start_test(project, content, emulator.step_seconds(parsed))

        buttons = tk.Frame(body, bg=T.PANEL)
        buttons.pack(fill="x", pady=(10, 0))
        make_button(buttons, "Run test", start, kind="primary").pack(side="right")
        make_button(buttons, "Cancel", dialog.destroy).pack(side="right", padx=(0, 8))
        show_location()
        self._test_dialog = dialog
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        show_dialog(dialog, self.root)
        dialog.grab_set()

    def _start_test(self, project: Project, steps: str, seconds: float) -> None:
        if self.busy:
            return
        # Start-up, closing and per-step overhead on top of the requested waits. The install is not counted:
        # EmulatorJob starts this limit again for as long as the worker is waiting on one.
        timeout = seconds + emulator.START_TIMEOUT_SECONDS + 150
        try:
            self._job = EmulatorJob(project.root, steps, timeout)
        except OSError as exc:
            messagebox.showerror("Could not start the test", str(exc), parent=self.root)
            return
        self._cancel_text = "Cancel test"
        self._set_busy(True, "Starting Vita3K…")
        self.root.after(80, lambda: self._poll_task(project))

    # ------------------------------------------------------------------ package build

    def _build_plan(self, project: Project, source: Path) -> str:
        """What "Build package" is about to do with this source, in a sentence."""
        kept = port_draft.draft_folder(source)
        if (project.root / kept / "CMakeLists.txt").is_file():
            return f"It uses the build file in this project's {kept} folder."
        folders, makefiles = port_draft.find_vita_builds(source)
        if folders == ["."]:
            return "It uses the folder's own Vita build."
        if len(folders) == 1:
            return f"It uses the folder's own Vita build in {folders[0]}."
        if folders:
            chosen = (project.root / kept / "vita.toml").is_file()
            return (f"There are Vita builds in several folders ({', '.join(folders[:5])}). "
                    + (f"It follows the vita.toml in this project's {kept} folder." if chosen
                       else "The build will stop and say how to choose one."))
        unused = f" Its Vita Makefile ({makefiles[0]}) is not used: VitaForge cannot run it." if makefiles else ""
        return (f"This folder has no Vita build VitaForge can run, so it writes a draft into this project's {kept} "
                f"folder and tries it. Many games will not build or run without code changes.{unused}")

    def _open_build_dialog(self) -> None:
        if self.busy or not self.project or "source" not in self.project.artifacts:
            return
        if not self._attachment_is_current("source"):
            return
        project = self.project
        source = Path(project.artifacts["source"]["path"])
        if not source.is_dir():
            messagebox.showerror("Cannot build", "The source folder is no longer available.", parent=self.root)
            return
        try:
            distribution = wsl_distribution([source, project.root]) if os.name == "nt" else None
            plan = self._build_plan(project, source)
            if changes := AiChanges(project.root, source):
                plan += f" It includes an AI's changes to {changes.in_words()}."
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cannot build", str(exc), parent=self.root)
            return
        dialog = tk.Toplevel(self.root, bg=T.PANEL)
        dialog.withdraw()
        dialog.title("Build package")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        body = tk.Frame(dialog, bg=T.PANEL)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        for content, font, colour in (
            (source.name, T.FONT_SECTION, T.TEXT),
            (plan, T.FONT, T.TEXT),
            ("This copies the folder and builds the copy with your VitaSDK"
             + (f" in the WSL distribution {distribution}" if distribution else " in WSL" if os.name == "nt" else "")
             + ". A finished package is saved in this project and attached.",
             T.FONT, T.TEXT),
            ("Building runs the project's build scripts on your PC. They can do anything your Linux user can, "
             "including changing your source folder and your Windows files. Only build source you wrote or trust.", T.FONT, T.WARNING),
        ):
            tk.Label(body, text=content, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w",
                     wraplength=520).pack(fill="x", pady=(0, 10))

        def start():
            dialog.destroy()
            self._start_build(project, source)

        buttons = tk.Frame(body, bg=T.PANEL)
        buttons.pack(fill="x")
        make_button(buttons, "Build", start, kind="primary").pack(side="right")
        make_button(buttons, "Cancel", dialog.destroy).pack(side="right", padx=(0, 8))
        settings = self._control_settings(project, source)
        if settings:
            make_button(buttons, "Change controls", lambda: self._open_controls(dialog, settings, source.name),
                        kind="ghost").pack(side="left")
        self._build_dialog = dialog
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        show_dialog(dialog, self.root)
        dialog.grab_set()

    @staticmethod
    def _control_settings(project: Project, source: Path) -> Path | None:
        """The settings file of this source's draft, if it has controls to change."""
        kept = project.root / port_draft.draft_folder(source)
        settings = kept / port_draft.ADDED_SETTINGS
        try:
            code = (kept / port_draft.ADDED_CODE / "vitaforge_draft.c").read_text(encoding="utf-8")
            return settings if controls.can_change(code, settings.read_text(encoding="utf-8")) else None
        except (OSError, ValueError):
            return None

    def _open_controls(self, dialog: tk.Toplevel, settings: Path, game: str) -> None:
        def saved(changed: bool) -> None:
            if changed:
                self._set_status("Controls saved. Build the package to use them.")

        try:
            self._controls = ControlsDialog(dialog, settings, game, saved)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cannot change the controls", str(exc), parent=dialog)
            return
        self._controls.window.bind("<Destroy>", lambda event: event.widget is self._controls.window
                                   and dialog.winfo_exists() and dialog.grab_set(), add="+")

    def _start_build(self, project: Project, source: Path, then=None) -> bool:
        """`then` is called once with (result, log, problem) when the build ends, unless VitaForge is closing."""
        if self.busy:
            return False
        try:
            self._job = BuildJob(project.root, source)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not start the build", str(exc), parent=self.root)
            return False
        self._after_build = then
        self._cancel_text = "Cancel build"
        self._set_busy(True, "Starting the build…")
        self.root.after(80, lambda: self._poll_task(project))
        return True

    def _build_ended(self, result: dict | None, log: str = "", problem: str = "") -> None:
        then, self._after_build = self._after_build, None
        if then:
            then(result, log, problem)

    def _show_install_question(self) -> None:
        """Ask about an install VitaForge cannot judge, without stopping it being watched; take the question
        away as soon as it no longer stands."""
        question = self._job.pending_question() if isinstance(self._job, EmulatorJob) else None
        if self._question_dialog is not None and question != self._question_asked:
            self._question_dialog.destroy()
            self._question_dialog = None
        if question is None or self._question_dialog is not None:
            return
        job, minutes = self._job, emulator.INSTALL_STALL_SECONDS // 60
        dialog = tk.Toplevel(self.root, bg=T.PANEL)
        dialog.withdraw()
        dialog.title("Is Vita3K still installing?")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        body = tk.Frame(dialog, bg=T.PANEL)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        for content, font, colour in (
            ("VitaForge can't tell whether the install is still running", T.FONT_SECTION, T.TEXT),
            (f"Vita3K is still busy, but for {minutes} minutes it has not started on another file or made the "
             "current one bigger. The install may have failed, or be doing something VitaForge can't see.",
             T.FONT, T.TEXT),
            ("If a Vita3K window shows an error, or its list of games with nothing being installed, the install "
             "has ended.", T.FONT, T.TEXT),
            ("Closing Vita3K during an install can leave this game incomplete in Vita3K. If you are not sure, keep "
             f"waiting: VitaForge will ask again in {minutes} minutes.", T.FONT, T.WARNING),
        ):
            tk.Label(body, text=content, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w",
                     wraplength=520).pack(fill="x", pady=(0, 10))

        def choose(close: bool) -> None:
            try:
                job.answer(question, close)
            except OSError as exc:
                self._set_status(f"Could not pass that on, try again: {exc}")
                return
            self._show_install_question()

        buttons = tk.Frame(body, bg=T.PANEL)
        buttons.pack(fill="x")
        make_button(buttons, "Keep waiting", lambda: choose(False), kind="primary").pack(side="right")
        make_button(buttons, "Close Vita3K", lambda: choose(True)).pack(side="right", padx=(0, 8))
        dialog.protocol("WM_DELETE_WINDOW", lambda: choose(False))
        dialog.bind("<Escape>", lambda _event: choose(False))
        show_dialog(dialog, self.root)
        dialog.lift()
        self._question_dialog, self._question_asked = dialog, question

    def _cancel_inspection(self) -> None:
        if self._job:
            try:
                self._job.cancel()
            except OSError as exc:
                self._closing = False  # or the window would close by itself later, without saving the result
                self._set_status(f"Could not cancel: {exc}")
                return
            self._canceling = True
            self._draw()
            self._set_status(self._job.stopping_status() if isinstance(self._job, EmulatorJob)
                             else "Canceling…")

    def _close(self) -> None:
        if self._job:
            self._closing = True
            self._cancel_inspection()
        else:
            self.root.destroy()

    def _poll_task(self, project: Project) -> None:
        if self._job is None:
            return
        try:
            result = self._job.poll()
        except (OSError, ProjectError) as exc:
            if self._job.process.poll() is None:
                self._set_status(f"Waiting for the run to end: {exc}")
                self.root.after(80, lambda: self._poll_task(project))
                return
            self._job = None
            if self._closing:
                self.root.destroy()
                return
            self._show_install_question()
            self._set_busy(False, str(exc))
            self._build_ended(None, problem=str(exc))
            return
        if result is None:
            self._show_install_question()
            if self._question_dialog is not None:
                self._set_status("VitaForge can't tell whether Vita3K is still installing. Answer the question "
                                 "window.")
            elif isinstance(self._job, EmulatorJob) and self._job.cancel_reason:
                self._set_status(self._job.stopping_status())
            elif isinstance(self._job, (EmulatorJob, BuildJob)) and not self._job.cancel_reason:
                self._set_status(self._job.progress() or "Starting…")
            self.root.after(80, lambda: self._poll_task(project))
            return
        files = getattr(self._job, "files", None)
        build = self._job if isinstance(self._job, BuildJob) else None
        self._job = None
        if self._closing:
            self.root.destroy()
            return
        self._show_install_question()
        try:
            if build:
                # The builder returns what happened; the saved result is made here, by the project's owner.
                result = packaging.build_result(artifact_metadata("source", build.source), result, build.package_path)
            self.inspections.save_snapshot(project, result, files)
        except ProjectChanged as exc:
            self._set_busy(False)
            message = str(exc)
            if build and build.package_path:
                message += f" The package that was built is still in {build.package_path}."
            self._explain_change("Result not saved", message)
            self._build_ended(None, problem=message)
            return
        except (ProjectError, OSError) as exc:
            self._set_busy(False, "The result could not be saved.")
            messagebox.showerror("Result not saved", str(exc), parent=self.root)
            self._build_ended(None, problem=str(exc))
            return
        not_added = None
        if build and build.package_path:
            try:
                self.store.attach(project, "vpk", build.package_path)
            except (ProjectError, OSError) as exc:
                not_added = exc
        self._set_busy(False)
        self.selected_report = result["id"]
        if self.current_tab != "chat":  # someone may be writing there
            self.current_tab = "inspections"
        self._set_status(f"{title_of(result)} of {result['artifact']['name']} is finished and saved.")
        self._refresh()
        if not_added:
            messagebox.showerror("Package not added", f"The build worked and its result is saved, but the package could "
                                 f"not be added to the project: {not_added}\n\nAdd it with Choose .vpk. It is in "
                                 f"{build.package_path}.", parent=self.root)
        self._build_ended(result, (files or {}).get("vita-build.log", b"").decode("utf-8", "replace"))


def run() -> None:
    remove_abandoned()
    root = tk.Tk()
    root.withdraw()  # until there is something to see
    VitaForgeApp(root)
    root.update_idletasks()
    root.deiconify()
    root.mainloop()
