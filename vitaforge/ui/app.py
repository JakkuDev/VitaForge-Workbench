"""Tkinter workbench UI. All inspection work is delegated to vitaforge.core services."""
from __future__ import annotations

import json
import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog
from tkinter.scrolledtext import ScrolledText

from ..builder.command import wsl_distribution
from ..core import emulator, packaging, port_draft
from ..core.inspections import KIND_LABELS
from ..core.projects import (
    ARTIFACT_KINDS,
    ARTIFACT_LABELS,
    Project,
    ProjectError,
    ProjectStore,
    Workspace,
    default_config_dir,
    suggest_folder_name,
    validate_project_name,
)
from ..core.reports import LEVEL_LABELS, SEVERITY_LABELS, render_markdown, render_text
from ..core.service import InspectionService, artifact_metadata
from ..emu import vita3k_win32
from .inspection_job import BuildJob, EmulatorJob, InspectionJob
from . import theme as T

ARTIFACT_HELP = {
    "source": "C/C++ project scan",
    "executable": "PE metadata and imports",
    "vpk": "Structure and metadata validation",
}
ARTIFACT_ACTION = {
    "source": "Choose folder",
    "executable": "Choose file",
    "vpk": "Choose file",
}


class VitaForgeApp:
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
        self._main_controls: list[tuple[tk.Widget, bool]] = []
        self._result: dict | None = None
        self._report_entries: list[dict] = []
        self._history_list: tk.Listbox | None = None
        self._report_text: ScrolledText | None = None
        self._report_title: tk.Label | None = None
        self._report_meta: tk.Label | None = None
        self._report_images: list[tk.PhotoImage] = []
        self._test_steps = emulator.DEFAULT_STEPS
        self._question_dialog: tk.Toplevel | None = None
        self._question_asked: int | None = None

        self.root.title("VitaForge")
        self.root.geometry("1240x820")
        self.root.minsize(1040, 700)
        self.root.configure(bg=T.BG)
        self._build_shell()
        self._render_recent()
        self._load_initial_project()
        self._refresh()

    # ------------------------------------------------------------------ layout

    def _build_shell(self) -> None:
        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_columnconfigure(0, minsize=270, weight=0)
        self.root.grid_columnconfigure(1, weight=1)

        sidebar = tk.Frame(self.root, bg=T.SIDEBAR, width=270)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_rowconfigure(3, weight=1)
        sidebar.grid_columnconfigure(0, weight=1)

        brand = tk.Frame(sidebar, bg=T.SIDEBAR)
        brand.grid(row=0, column=0, sticky="ew", padx=22, pady=(24, 18))
        tk.Label(brand, text="VitaForge", font=T.FONT_BRAND, bg=T.SIDEBAR, fg=T.ACCENT).pack(anchor="w")
        tk.Label(brand, text="Porting workbench", font=T.FONT_SMALL, bg=T.SIDEBAR, fg=T.MUTED).pack(anchor="w")

        actions = tk.Frame(sidebar, bg=T.SIDEBAR)
        actions.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 20))
        self.new_button = self._button(actions, "New project", self._new_project, kind="primary")
        self.new_button.pack(fill="x", pady=(0, 8))
        self.open_button = self._button(actions, "Open folder", self._open_project_dialog)
        self.open_button.pack(fill="x")

        tk.Label(
            sidebar, text="RECENT PROJECTS", font=(T.FONT_SMALL[0], 8, "bold"),
            bg=T.SIDEBAR, fg=T.MUTED,
        ).grid(row=2, column=0, sticky="w", padx=22, pady=(0, 8))
        self.recent_frame = tk.Frame(sidebar, bg=T.SIDEBAR)
        self.recent_frame.grid(row=3, column=0, sticky="nsew", padx=10)

        footer = tk.Frame(sidebar, bg=T.SIDEBAR)
        footer.grid(row=4, column=0, sticky="ew", padx=22, pady=18)
        tk.Label(
            footer, text="0.7.0 preview · Local workspace", font=T.FONT_SMALL, bg=T.SIDEBAR, fg=T.MUTED,
        ).pack(anchor="w")
        tk.Label(
            footer, text="Inspection only reads files.\nBuilding and testing run code,\nafter you confirm.",
            font=T.FONT_SMALL, bg=T.SIDEBAR, fg=T.MUTED, justify="left",
        ).pack(anchor="w", pady=(4, 0))

        self.main = tk.Frame(self.root, bg=T.BG)
        self.main.grid(row=0, column=1, sticky="nsew")
        self.main.grid_rowconfigure(0, weight=1)
        self.main.grid_columnconfigure(0, weight=1)

        status_bar = tk.Frame(self.root, bg=T.SIDEBAR, highlightbackground=T.BORDER, highlightthickness=1)
        status_bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.cancel_button = self._button(status_bar, "Cancel inspection", self._cancel_inspection)
        self.cancel_button.pack(side="right", padx=12, pady=3)
        self.cancel_button.config(state="disabled")
        self.status_var = tk.StringVar(value="Ready")
        tk.Label(
            status_bar, textvariable=self.status_var, font=T.FONT_SMALL,
            bg=T.SIDEBAR, fg=T.MUTED, anchor="w",
        ).pack(fill="x", padx=18, pady=7)

    @staticmethod
    def _button(parent, text, command, kind: str = "secondary", **kwargs) -> tk.Button:
        if kind == "primary":
            bg, fg, active_bg, active_fg = T.ACCENT, T.ACCENT_TEXT, "#8ef0dc", T.ACCENT_TEXT
        elif kind == "ghost":
            bg, fg, active_bg, active_fg = parent.cget("bg"), T.ACCENT, T.PANEL_ALT, T.ACCENT
        else:
            bg, fg, active_bg, active_fg = T.PANEL_ALT, T.TEXT, "#2b4560", T.TEXT
        return tk.Button(
            parent, text=text, command=command, relief="flat", bd=0, highlightthickness=0,
            bg=bg, fg=fg, activebackground=active_bg, activeforeground=active_fg,
            disabledforeground=T.MUTED, font=T.FONT_BOLD, padx=13, pady=8,
            cursor="hand2", **kwargs,
        )

    @staticmethod
    def _clear(widget: tk.Widget) -> None:
        for child in widget.winfo_children():
            child.destroy()

    def _register_main_control(self, widget: tk.Widget, enabled_when_idle: bool = True) -> None:
        self._main_controls.append((widget, enabled_when_idle))

    def _apply_control_states(self) -> None:
        for widget in (self.new_button, self.open_button):
            widget.config(state="disabled" if self.busy else "normal")
        for widget, enabled in self._main_controls:
            try:
                widget.config(state="normal" if enabled and not self.busy else "disabled")
            except tk.TclError:
                pass

    def _set_busy(self, busy: bool, message: str | None = None) -> None:
        self.busy = busy
        if not busy:
            self.cancel_button.config(text="Cancel inspection")
        self.cancel_button.config(state="normal" if busy else "disabled")
        if message is not None:
            self.status_var.set(message)
        self._apply_control_states()

    def _set_status(self, text: str) -> None:
        self.status_var.set(text)

    # ------------------------------------------------------------------ project lifecycle

    def _load_initial_project(self) -> None:
        for entry in self.workspace.entries():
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
            self._set_status("Wait for the current inspection to finish before switching projects.")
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
        self.current_tab = "overview"
        self.selected_report = project.reports[-1]["id"] if project.reports else None
        self._result = None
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
                "A VitaForge project already exists at that location. Use Open folder to open it.",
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

    def _attach(self, kind: str) -> None:
        if self.busy or not self.project:
            return
        if kind == "source":
            selected = filedialog.askdirectory(parent=self.root, title="Choose C/C++ source folder")
        elif kind == "executable":
            selected = filedialog.askopenfilename(
                parent=self.root, title="Choose executable file",
                filetypes=[("Windows executables", "*.exe *.dll"), ("All files", "*.*")],
            )
        else:
            selected = filedialog.askopenfilename(
                parent=self.root, title="Choose VPK package",
                filetypes=[("PS Vita packages", "*.vpk"), ("All files", "*.*")],
            )
        if not selected:
            return
        try:
            self.store.attach(self.project, kind, selected)
        except ProjectError as exc:
            messagebox.showerror("Could not attach artifact", str(exc), parent=self.root)
            return
        artifact = self.project.artifacts[kind]
        self._set_status(f"Attached {ARTIFACT_LABELS[kind].lower()}: {artifact['path']}")
        self._refresh()

    # ------------------------------------------------------------------ sidebar

    def _render_recent(self) -> None:
        self._clear(self.recent_frame)
        entries = self.workspace.entries()
        if not entries:
            tk.Label(
                self.recent_frame, text="No recent projects yet.", font=T.FONT_SMALL,
                bg=T.SIDEBAR, fg=T.MUTED, anchor="w",
            ).pack(fill="x", padx=12, pady=6)
            return
        for item in entries:
            active = bool(self.project and Path(item["path"]) == self.project.root)
            row_bg = T.PANEL_ALT if active else T.SIDEBAR
            row = tk.Frame(self.recent_frame, bg=row_bg, cursor="hand2")
            row.pack(fill="x", pady=2)
            if active:
                tk.Frame(row, bg=T.ACCENT, width=3).pack(side="left", fill="y")
            text = tk.Frame(row, bg=row_bg)
            text.pack(side="left", fill="x", expand=True, padx=9, pady=7)
            label = item["name"] + ("" if item["exists"] else "  (missing)")
            name_label = tk.Label(
                text, text=label, font=T.FONT_BOLD, bg=row_bg,
                fg=T.TEXT if item["exists"] else T.MUTED, anchor="w",
            )
            name_label.pack(fill="x")
            path_label = tk.Label(
                text, text=item["path"], font=T.FONT_SMALL, bg=row_bg, fg=T.MUTED,
                anchor="w", justify="left", wraplength=205,
            )
            path_label.pack(fill="x")
            callback = lambda _event, path=item["path"]: self._open_project_path(Path(path))
            for widget in (row, text, name_label, path_label):
                widget.bind("<Button-1>", callback)

    # ------------------------------------------------------------------ main rendering

    def _refresh(self) -> None:
        self.root.title(f"VitaForge — {self.project.name}" if self.project else "VitaForge")
        self._render_recent()
        self._render_main()
        self._apply_control_states()

    def _render_main(self) -> None:
        self._clear(self.main)
        self._main_controls = []
        if not self.project:
            self._render_welcome(self.main)
            return

        header = tk.Frame(self.main, bg=T.BG)
        header.pack(fill="x", padx=32, pady=(24, 0))
        tk.Label(header, text=self.project.name, font=T.FONT_TITLE, bg=T.BG, fg=T.TEXT).pack(anchor="w")
        tk.Label(
            header, text=str(self.project.root), font=T.FONT_SMALL, bg=T.BG, fg=T.MUTED,
        ).pack(anchor="w", pady=(3, 0))

        tabs = tk.Frame(self.main, bg=T.BG)
        tabs.pack(fill="x", padx=32, pady=(16, 0))
        history = f"Inspections ({len(self.project.reports)})" if self.project.reports else "Inspections"
        for key, label in (("overview", "Overview"), ("inspections", history)):
            active = self.current_tab == key
            tk.Button(
                tabs, text=label, command=lambda k=key: self._switch_tab(k),
                relief="flat", bd=0, highlightthickness=0, cursor="hand2",
                bg=T.PANEL_ALT if active else T.BG, fg=T.ACCENT if active else T.MUTED,
                activebackground=T.PANEL_ALT, activeforeground=T.ACCENT,
                font=T.FONT_BOLD, padx=14, pady=8,
            ).pack(side="left", padx=(0, 6))

        content = tk.Frame(self.main, bg=T.BG)
        content.pack(fill="both", expand=True, padx=32, pady=(14, 18))
        if self.current_tab == "inspections":
            self._render_inspections(content)
        else:
            self._render_overview(content)

    def _switch_tab(self, tab: str) -> None:
        self.current_tab = tab
        self._render_main()
        self._apply_control_states()

    def _render_welcome(self, parent: tk.Frame) -> None:
        body = tk.Frame(parent, bg=T.BG)
        body.pack(fill="both", expand=True, padx=48, pady=24)
        tk.Label(
            body, text="Start a porting project", font=("Segoe UI", 22, "bold"),
            bg=T.BG, fg=T.TEXT,
        ).pack(anchor="w")
        tk.Label(
            body,
            text="Create a local project folder, attach files you want to assess, and keep every inspection snapshot together.",
            font=T.FONT, bg=T.BG, fg=T.MUTED, justify="left", wraplength=660,
        ).pack(anchor="w", pady=(10, 22))
        buttons = tk.Frame(body, bg=T.BG)
        buttons.pack(anchor="w", pady=(0, 28))
        self._button(buttons, "New project", self._new_project, kind="primary").pack(side="left", padx=(0, 10))
        self._button(buttons, "Open folder", self._open_project_dialog).pack(side="left")

        panel = tk.Frame(body, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        panel.pack(fill="x")
        inner = tk.Frame(panel, bg=T.PANEL)
        inner.pack(fill="x", padx=20, pady=18)
        tk.Label(inner, text="What this preview does", font=T.FONT_SECTION, bg=T.PANEL, fg=T.TEXT).pack(anchor="w")
        for text in (
            "• Inspect C/C++ source folders, Windows executables and VPK packages.",
            "• Build a Vita package from source, drafting a Vita build if the game has none.",
            "• Test a package in the Vita3K emulator on Windows.",
            "• Save structured JSON, Markdown and text snapshots with full history per project.",
            "• Keep imports, package blockers and capability status visible in one place.",
        ):
            tk.Label(inner, text=text, font=T.FONT, bg=T.PANEL, fg=T.MUTED, justify="left").pack(anchor="w", pady=3)
        tk.Label(
            inner,
            text="Not available: automatic Windows game conversion or dependency installation. Builds need VitaSDK, and a drafted build may still need work before the game runs. Emulator tests need Windows and Vita3K.",
            font=T.FONT_SMALL, bg=T.PANEL, fg=T.WARNING, justify="left", wraplength=620,
        ).pack(anchor="w", pady=(10, 0))
        self._render_capability_guide(body, top_pady=24)

    def _render_overview(self, parent: tk.Frame) -> None:
        heading = tk.Frame(parent, bg=T.BG)
        heading.pack(fill="x", pady=(0, 10))
        tk.Label(heading, text="Artifacts", font=T.FONT_SECTION, bg=T.BG, fg=T.TEXT).pack(side="left")
        tk.Label(
            heading, text="Local files are inspected as data only.", font=T.FONT_SMALL, bg=T.BG, fg=T.MUTED,
        ).pack(side="left", padx=(12, 0), pady=(4, 0))

        cards = tk.Frame(parent, bg=T.BG)
        cards.pack(fill="x")
        for index, kind in enumerate(ARTIFACT_KINDS):
            cards.grid_columnconfigure(index, weight=1, uniform="cards")
            self._render_artifact_card(cards, kind, index)

        self._render_latest_result(parent)
        self._render_capability_guide(parent, top_pady=14)

    def _render_artifact_card(self, parent: tk.Frame, kind: str, column: int) -> None:
        attachment = self.project.artifacts.get(kind) if self.project else None
        path = Path(attachment["path"]) if attachment else None
        attached = bool(path)
        exists = bool(path and path.exists())
        card = tk.Frame(parent, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 6, 0 if column == 2 else 6))
        inner = tk.Frame(card, bg=T.PANEL)
        inner.pack(fill="both", expand=True, padx=15, pady=13)
        inner.grid_columnconfigure(0, weight=1)

        top = tk.Frame(inner, bg=T.PANEL)
        top.grid(row=0, column=0, sticky="ew")
        tk.Label(top, text=ARTIFACT_LABELS[kind], font=T.FONT_BOLD, bg=T.PANEL, fg=T.TEXT).pack(side="left")
        state_text = "ATTACHED" if attached and exists else ("MISSING" if attached else "NOT ATTACHED")
        colour, background = (T.SUCCESS, T.SUCCESS_BG) if attached and exists else (
            (T.WARNING, T.WARNING_BG) if attached else (T.MUTED, T.PANEL_ALT)
        )
        tk.Label(
            top, text=state_text, font=(T.FONT_SMALL[0], 8, "bold"), bg=background, fg=colour,
            padx=7, pady=2,
        ).pack(side="right")

        if attached:
            display = str(path)
            if not exists:
                display += "  (no longer available)"
        else:
            display = "Nothing attached yet."
        tk.Label(
            inner, text=display, font=T.FONT_SMALL, bg=T.PANEL, fg=T.TEXT if attached else T.MUTED,
            justify="left", anchor="w", wraplength=205,
        ).grid(row=1, column=0, sticky="ew", pady=(10, 2))
        tk.Label(
            inner, text=ARTIFACT_HELP[kind], font=T.FONT_SMALL, bg=T.PANEL, fg=T.MUTED, anchor="w",
        ).grid(row=2, column=0, sticky="ew")

        actions = tk.Frame(inner, bg=T.PANEL)
        actions.grid(row=3, column=0, sticky="w", pady=(12, 0))
        attach_text = "Change" if attached else ARTIFACT_ACTION[kind]
        attach_button = self._button(actions, attach_text, lambda k=kind: self._attach(k))
        attach_button.pack(side="left", padx=(0, 6))
        self._register_main_control(attach_button, True)
        inspect_button = self._button(
            actions, "Inspect", lambda k=kind: self._start_inspection(k),
            kind="primary" if attached and exists else "secondary",
        )
        inspect_button.pack(side="left")
        self._register_main_control(inspect_button, bool(attached and exists))
        if kind == "source":
            build_button = self._button(inner, "Build package", self._open_build_dialog)
            build_button.grid(row=4, column=0, sticky="w", pady=(8, 0))
            self._register_main_control(build_button, bool(attached and exists))
        if kind == "vpk":
            test_button = self._button(inner, "Test in emulator", self._open_test_dialog)
            test_button.grid(row=4, column=0, sticky="w", pady=(8, 0))
            self._register_main_control(test_button, bool(attached and exists and os.name == "nt"))

    def _render_latest_result(self, parent: tk.Frame) -> None:
        reports = self.project.reports if self.project else []
        header = tk.Frame(parent, bg=T.BG)
        header.pack(fill="x", pady=(18, 8))
        tk.Label(header, text="Latest inspection", font=T.FONT_SECTION, bg=T.BG, fg=T.TEXT).pack(side="left")
        if reports:
            open_button = self._button(header, "Open history", lambda: self._switch_tab("inspections"), kind="ghost")
            open_button.pack(side="right")
            self._register_main_control(open_button, True)

        panel = tk.Frame(parent, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        panel.pack(fill="x")
        inner = tk.Frame(panel, bg=T.PANEL)
        inner.pack(fill="x", padx=17, pady=14)
        if not reports:
            tk.Label(
                inner,
                text="No inspections yet. Attach an artifact above and choose Inspect to save the first snapshot.",
                font=T.FONT, bg=T.PANEL, fg=T.MUTED, justify="left", wraplength=760,
            ).pack(anchor="w")
            return
        try:
            result = self.store.load_result(self.project, reports[-1]["id"])
        except ProjectError as exc:
            tk.Label(inner, text=f"Saved result could not be loaded: {exc}", font=T.FONT, bg=T.PANEL, fg=T.BLOCKER).pack(anchor="w")
            return
        self._render_result_summary(inner, result, compact=False)

    def _render_result_summary(self, parent: tk.Frame, result: dict, compact: bool = True) -> None:
        kind = result.get("kind", "unknown")
        artifact = result.get("artifact", {})
        top = tk.Frame(parent, bg=T.PANEL)
        top.pack(fill="x")
        tk.Label(
            top, text=f"{result.get('title') or KIND_LABELS.get(kind, kind)} · {artifact.get('name', 'unknown')}",
            font=T.FONT_BOLD, bg=T.PANEL, fg=T.TEXT, anchor="w",
        ).pack(side="left")
        status = result.get("status")
        blocked = bool(result.get("blockers"))
        badge = self._run_badge(result)
        if badge:
            label, colour = badge
        elif status == "error":
            label, colour = "ERROR", T.BLOCKER
        elif blocked:
            label, colour = f"{len(result['blockers'])} BLOCKER(S)", T.BLOCKER
        else:
            label, colour = "NO BLOCKERS", T.SUCCESS
        tk.Label(top, text=label, font=(T.FONT_SMALL[0], 8, "bold"), bg=T.PANEL, fg=colour).pack(side="right")
        tk.Label(
            parent, text=f"{result.get('created_at', '')}  ·  {result.get('summary', '')}",
            font=T.FONT_SMALL, bg=T.PANEL, fg=T.MUTED, justify="left", anchor="w", wraplength=760,
        ).pack(fill="x", pady=(4, 8))

        blockers = result.get("blockers", [])
        if blockers:
            tk.Label(parent, text="Blockers", font=T.FONT_BOLD, bg=T.PANEL, fg=T.BLOCKER).pack(anchor="w")
            for item in blockers[:3]:
                tk.Label(
                    parent, text=f"• {item}", font=T.FONT, bg=T.PANEL, fg=T.TEXT,
                    justify="left", anchor="w", wraplength=760,
                ).pack(fill="x", padx=(6, 0), pady=1)
            if len(blockers) > 3:
                tk.Label(
                    parent, text=f"… and {len(blockers) - 3} more in Inspections.", font=T.FONT_SMALL,
                    bg=T.PANEL, fg=T.MUTED,
                ).pack(anchor="w", padx=(6, 0))

        findings = [item for item in result.get("findings", []) if item.get("severity") != "blocker"]
        if findings:
            tk.Label(
                parent,
                text=f"Other findings: {sum(1 for f in findings if f.get('severity') == 'warning')} warning(s), "
                     f"{sum(1 for f in findings if f.get('severity') == 'info')} note(s), "
                     f"{sum(1 for f in findings if f.get('severity') == 'pass')} passed check(s).",
                font=T.FONT_SMALL, bg=T.PANEL, fg=T.MUTED, anchor="w",
            ).pack(fill="x", pady=(6, 0))

        capacities = result.get("capabilities", [])
        if capacities:
            grid = tk.Frame(parent, bg=T.PANEL)
            grid.pack(fill="x", pady=(10, 0))
            grid.grid_columnconfigure(0, weight=1)
            grid.grid_columnconfigure(1, weight=1)
            for index, capability in enumerate(capacities[:6]):
                level = capability.get("level", "unknown")
                colour, background = T.LEVEL_COLOURS.get(level, (T.UNKNOWN, T.UNKNOWN_BG))
                label = LEVEL_LABELS.get(level, str(level).upper())
                item = tk.Frame(grid, bg=T.PANEL)
                item.grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 12), pady=3)
                tk.Label(item, text=label, font=(T.FONT_SMALL[0], 8, "bold"), bg=background, fg=colour, padx=6, pady=1).pack(side="left")
                tk.Label(item, text=capability.get("name", ""), font=T.FONT_SMALL, bg=T.PANEL, fg=T.TEXT).pack(side="left", padx=(7, 0))
            if len(capacities) > 6:
                tk.Label(
                    parent, text=f"… and {len(capacities) - 6} more capability entries in Inspections.",
                    font=T.FONT_SMALL, bg=T.PANEL, fg=T.MUTED,
                ).pack(anchor="w", pady=(4, 0))

    def _render_capability_guide(self, parent: tk.Frame, top_pady: int = 12) -> None:
        guide = tk.Frame(parent, bg=T.BG)
        guide.pack(fill="x", pady=(top_pady, 0))
        tk.Label(guide, text="Capability labels", font=T.FONT_SMALL, bg=T.BG, fg=T.MUTED).pack(anchor="w")
        row = tk.Frame(guide, bg=T.BG)
        row.pack(fill="x", pady=(5, 0))
        descriptions = {
            "supported": "works today",
            "experimental": "narrow or unverified",
            "unsupported": "not available",
            "unknown": "cannot determine yet",
        }
        for column, level in enumerate(("supported", "experimental", "unsupported", "unknown")):
            row.grid_columnconfigure(column, weight=1)
            colour, background = T.LEVEL_COLOURS[level]
            cell = tk.Frame(row, bg=T.BG)
            cell.grid(row=0, column=column, sticky="w")
            tk.Label(cell, text=level.upper(), font=(T.FONT_SMALL[0], 8, "bold"), bg=background, fg=colour, padx=6, pady=2).pack(anchor="w")
            tk.Label(cell, text=descriptions[level], font=T.FONT_SMALL, bg=T.BG, fg=T.MUTED).pack(anchor="w")
        tk.Label(
            guide,
            text="Arbitrary Windows games cannot be converted automatically. The separate experimental recompiler is not connected to this preview.",
            font=T.FONT_SMALL, bg=T.BG, fg=T.MUTED, anchor="w", justify="left", wraplength=660,
        ).pack(fill="x", pady=(7, 0))

    # ------------------------------------------------------------------ inspections view

    def _render_inspections(self, parent: tk.Frame) -> None:
        if not self.project or not self.project.reports:
            panel = tk.Frame(parent, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
            panel.pack(fill="x")
            tk.Label(
                panel,
                text="No saved inspections yet. Open the Overview tab, attach an artifact and choose Inspect.",
                font=T.FONT, bg=T.PANEL, fg=T.MUTED, justify="left", wraplength=720,
            ).pack(anchor="w", padx=18, pady=18)
            if self.project:
                self._add_recovery_button(panel)
            return
        self._report_entries = list(reversed(self.project.reports))
        ids = [entry["id"] for entry in self._report_entries]
        if self.selected_report not in ids:
            self.selected_report = ids[0]

        parent.grid_rowconfigure(0, weight=1)
        parent.grid_columnconfigure(0, minsize=235, weight=0)
        parent.grid_columnconfigure(1, weight=1)

        history = tk.Frame(parent, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        history.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        tk.Label(history, text="History", font=T.FONT_BOLD, bg=T.PANEL, fg=T.TEXT).pack(anchor="w", padx=13, pady=(12, 6))
        self._add_recovery_button(history)
        listbox = tk.Listbox(
            history, bg=T.PANEL, fg=T.TEXT, selectbackground=T.PANEL_ALT, selectforeground=T.ACCENT,
            relief="flat", bd=0, highlightthickness=0, activestyle="none", font=T.FONT_SMALL,
            exportselection=False,
        )
        listbox.pack(fill="both", expand=True, padx=8, pady=(0, 10))
        for entry in self._report_entries:
            listbox.insert("end", self._history_label(entry))
        selected_index = ids.index(self.selected_report)
        listbox.selection_set(selected_index)
        listbox.see(selected_index)
        listbox.bind("<<ListboxSelect>>", self._history_selected)
        self._history_list = listbox

        viewer = tk.Frame(parent, bg=T.PANEL, highlightbackground=T.BORDER, highlightthickness=1)
        viewer.grid(row=0, column=1, sticky="nsew")
        viewer.grid_rowconfigure(1, weight=1)
        viewer.grid_columnconfigure(0, weight=1)
        toolbar = tk.Frame(viewer, bg=T.PANEL)
        toolbar.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 8))
        toolbar.grid_columnconfigure(0, weight=1)
        title_area = tk.Frame(toolbar, bg=T.PANEL)
        title_area.grid(row=0, column=0, sticky="ew")
        self._report_title = tk.Label(title_area, text="", font=T.FONT_BOLD, bg=T.PANEL, fg=T.TEXT, anchor="w")
        self._report_title.pack(fill="x")
        self._report_meta = tk.Label(
            title_area, text="", font=T.FONT_SMALL, bg=T.PANEL, fg=T.MUTED, anchor="w", justify="left",
        )
        self._report_meta.pack(fill="x")
        def wrap_header(event):
            width = max(100, event.width - 4)
            for label in (self._report_title, self._report_meta):
                if label is not None and int(label.cget("wraplength")) != width:
                    label.configure(wraplength=width)
        title_area.bind("<Configure>", wrap_header)
        actions = tk.Frame(toolbar, bg=T.PANEL)
        actions.grid(row=1, column=0, sticky="e", pady=(4, 0))
        for label, fmt in (("Export JSON", "json"), ("Export Markdown", "markdown"), ("Export text", "text")):
            self._button(actions, label, lambda fmt=fmt: self._export_report(fmt), kind="ghost").pack(side="left", padx=(8, 0))

        text = ScrolledText(
            viewer, bg=T.PANEL, fg=T.TEXT, font=T.FONT, wrap="word", relief="flat", bd=0,
            highlightthickness=0, padx=16, pady=10, insertbackground=T.TEXT,
        )
        text.grid(row=1, column=0, sticky="nsew", padx=(8, 4), pady=(0, 10))
        self._configure_report_tags(text)
        self._report_text = text
        self._show_selected_report()

    @staticmethod
    def _history_label(entry: dict) -> str:
        when = entry.get("created_at", "")[:16].replace("T", " ")
        kind = KIND_LABELS.get(entry.get("kind"), entry.get("kind", "Inspection"))
        name = entry.get("artifact_name", "")
        if entry.get("run_title"):
            kind = str(entry["run_title"])
        if len(name) > 27:
            name = name[:26] + "…"
        if entry.get("run_outcome"):
            state = str(entry["run_outcome"])
        elif entry.get("status") == "error":
            state = "Error"
        elif entry.get("blocker_count", 0):
            state = f"{entry['blocker_count']} blocker(s)"
        elif entry.get("warning_count", 0):
            state = f"{entry['warning_count']} warning(s)"
        else:
            state = "Checks passed"
        return f"{when}  {kind}\n  {name}\n  {state}"

    def _history_selected(self, _event=None) -> None:
        if not self._history_list:
            return
        selected = self._history_list.curselection()
        if not selected:
            return
        index = selected[0]
        if index < len(self._report_entries):
            self.selected_report = self._report_entries[index]["id"]
            self._show_selected_report()

    @staticmethod
    def _configure_report_tags(text: ScrolledText) -> None:
        text.tag_configure("title", font=T.FONT_TITLE, foreground=T.TEXT, spacing3=2)
        text.tag_configure("meta", font=T.FONT_SMALL, foreground=T.MUTED, spacing3=10)
        text.tag_configure("section", font=T.FONT_SECTION, foreground=T.ACCENT, spacing1=12, spacing3=4)
        text.tag_configure("body", font=T.FONT, foreground=T.TEXT, spacing3=2)
        text.tag_configure("muted", font=T.FONT_SMALL, foreground=T.MUTED, spacing3=2)
        text.tag_configure("mono", font=T.FONT_MONO, foreground=T.TEXT, lmargin1=12, lmargin2=12, spacing3=1)
        for severity, (colour, background) in T.SEVERITY_COLOURS.items():
            text.tag_configure(severity, font=T.FONT, foreground=colour, background=background, spacing3=3)
        for level, (colour, background) in T.LEVEL_COLOURS.items():
            text.tag_configure(level, font=T.FONT_BOLD, foreground=colour, background=background, spacing3=2)

    def _show_selected_report(self) -> None:
        if not self.project or not self.selected_report or not self._report_text:
            return
        try:
            result = self.store.load_result(self.project, self.selected_report)
        except ProjectError as exc:
            self._write_report_error(str(exc))
            return
        self._result = result
        self._write_report(result)

    def _write_report_error(self, message: str) -> None:
        text = self._report_text
        if not text:
            return
        text.config(state="normal")
        text.delete("1.0", "end")
        text.insert("end", "Could not load inspection\n", "title")
        text.insert("end", message + "\n", "blocker")
        text.config(state="disabled")
        if self._report_title:
            self._report_title.config(text="Unavailable result")
        if self._report_meta:
            self._report_meta.config(text="")

    def _write_report(self, result: dict) -> None:
        text = self._report_text
        if not text:
            return
        kind = result.get("kind", "unknown")
        artifact = result.get("artifact", {})
        if self._report_title:
            self._report_title.config(text=f"{result.get('title') or KIND_LABELS.get(kind, kind)} · {artifact.get('name', 'unknown')}")
        if self._report_meta:
            self._report_meta.config(text=f"{result.get('created_at', '')}  ·  {artifact.get('path', '')}")
        text.config(state="normal")
        text.delete("1.0", "end")
        text.insert("end", f"{result.get('title') or KIND_LABELS.get(kind, kind)} · {artifact.get('name', 'unknown')}\n", "title")
        text.insert("end", f"{result.get('created_at', '')}  ·  status: {result.get('status', 'unknown')}\n", "meta")

        text.insert("end", "Summary\n", "section")
        text.insert("end", str(result.get("summary", "")) + "\n", "body")
        if result.get("status") == "error" and result.get("error"):
            text.insert("end", f"\n{result['error']}\n", "blocker")
        self._insert_screenshots(text, result)

        text.insert("end", "Compatibility findings\n", "section")
        findings = result.get("findings", [])
        if not findings:
            text.insert("end", "No findings were recorded.\n", "muted")
        for finding in findings:
            severity = finding.get("severity", "info")
            tag = severity if severity in T.SEVERITY_COLOURS else "info"
            label = SEVERITY_LABELS.get(severity, str(severity).upper())
            text.insert("end", f"{label}  {finding.get('category', 'Finding')}\n", tag)
            text.insert("end", f"{finding.get('message', '')}\n\n", "body")

        text.insert("end", "Capability status\n", "section")
        capabilities = result.get("capabilities", [])
        if not capabilities:
            text.insert("end", "No capability assessment was recorded.\n", "muted")
        for capability in capabilities:
            level = capability.get("level", "unknown")
            tag = level if level in T.LEVEL_COLOURS else "unknown"
            label = LEVEL_LABELS.get(level, str(level).upper())
            text.insert("end", f"{label}  {capability.get('name', 'Capability')}\n", tag)
            text.insert("end", f"{capability.get('detail', '')}\n\n", "body")

        text.insert("end", "Details\n", "section")
        text.insert("end", str(result.get("details_text", "")) + "\n", "mono")

        text.insert("end", "Limitations\n", "section")
        limitations = result.get("limitations", [])
        if not limitations:
            text.insert("end", "None recorded.\n", "muted")
        for item in limitations:
            text.insert("end", f"• {item}\n", "muted")
        text.config(state="disabled")
        text.see("1.0")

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

    def _add_recovery_button(self, parent: tk.Frame) -> None:
        control = self._button(parent, "Recover snapshot", self._recover_snapshot, kind="ghost")
        control.pack(anchor="w", padx=8, pady=(0, 8))
        self._register_main_control(control)

    def _recover_snapshot(self) -> None:
        if self.busy or not self.project:
            return
        selection = filedialog.askdirectory(
            parent=self.root, title="Select a finalized inspection snapshot",
            initialdir=self.project.reports_dir,
        )
        if not selection:
            return
        try:
            result = self.inspections.recover_snapshot(self.project, Path(selection))
        except (ProjectError, OSError) as exc:
            messagebox.showerror("Could not recover snapshot", str(exc), parent=self.root)
            return
        self.selected_report = result["id"]
        self._set_status("Snapshot restored to project history.")
        self._refresh()

    def _start_inspection(self, kind: str) -> None:
        if self.busy or not self.project or kind not in self.project.artifacts:
            return
        project = self.project
        artifact_name = Path(project.artifacts[kind]["path"]).name
        try:
            self._job = InspectionJob(project.root, kind)
        except OSError as exc:
            messagebox.showerror("Could not start inspection", str(exc), parent=self.root)
            return
        self._set_busy(True, f"Inspecting {artifact_name} locally…")
        self.root.after(80, lambda: self._poll_task(project))

    # ------------------------------------------------------------------ emulator test

    @staticmethod
    def _verdict(result: dict) -> str | None:
        data = result.get("data")
        verdict = data.get("verdict") if isinstance(data, dict) and data.get("type") == "emulator-test" else None
        return verdict if verdict in emulator.VERDICTS else None

    def _run_badge(self, result: dict) -> tuple[str, str] | None:
        verdict = self._verdict(result)
        if verdict:
            return emulator.VERDICTS[verdict].upper(), T.SUCCESS if verdict == "stayed-up" else T.BLOCKER
        data = result.get("data")
        if isinstance(data, dict) and data.get("type") == "package-build" and data.get("verdict") in packaging.VERDICTS:
            verdict = data["verdict"]
            return packaging.VERDICTS[verdict].upper(), T.SUCCESS if verdict == "built" else T.BLOCKER
        return None

    def _insert_screenshots(self, text: ScrolledText, result: dict) -> None:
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
        project = self.project
        try:
            package = emulator.package_identity(Path(project.artifacts["vpk"]["path"]))
        except ProjectError as exc:
            messagebox.showerror("Cannot test this package", str(exc), parent=self.root)
            return
        config_dir = default_config_dir()

        dialog = tk.Toplevel(self.root, bg=T.PANEL)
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

        self._button(body, "Choose Vita3K…", choose, kind="ghost").pack(anchor="w")
        steps = tk.Text(body, height=12, width=68, bg=T.BG, fg=T.TEXT, insertbackground=T.TEXT,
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
        self._button(buttons, "Run test", start, kind="primary").pack(side="right")
        self._button(buttons, "Cancel", dialog.destroy).pack(side="right", padx=(0, 8))
        show_location()
        self._test_dialog = dialog
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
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
        self.cancel_button.config(text="Cancel test")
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
        project = self.project
        source = Path(project.artifacts["source"]["path"])
        if not source.is_dir():
            messagebox.showerror("Cannot build", "The source folder is no longer available.", parent=self.root)
            return
        try:
            distribution = wsl_distribution([source, project.root]) if os.name == "nt" else None
            plan = self._build_plan(project, source)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Cannot build", str(exc), parent=self.root)
            return
        dialog = tk.Toplevel(self.root, bg=T.PANEL)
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
             + ". Your source folder is not changed. A finished package is saved in this project and attached.",
             T.FONT, T.TEXT),
            ("Building runs the project's build scripts on your PC. They can do anything your Linux user can, "
             "including reaching your Windows files. Only build source you wrote or trust.", T.FONT, T.WARNING),
        ):
            tk.Label(body, text=content, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w",
                     wraplength=520).pack(fill="x", pady=(0, 10))

        def start():
            dialog.destroy()
            self._start_build(project, source)

        buttons = tk.Frame(body, bg=T.PANEL)
        buttons.pack(fill="x")
        self._button(buttons, "Build", start, kind="primary").pack(side="right")
        self._button(buttons, "Cancel", dialog.destroy).pack(side="right", padx=(0, 8))
        self._build_dialog = dialog
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        dialog.grab_set()

    def _start_build(self, project: Project, source: Path) -> None:
        if self.busy:
            return
        try:
            self._job = BuildJob(project.root, source)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not start the build", str(exc), parent=self.root)
            return
        self.cancel_button.config(text="Cancel build")
        self._set_busy(True, "Starting the build…")
        self.root.after(80, lambda: self._poll_task(project))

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
        self._button(buttons, "Keep waiting", lambda: choose(False), kind="primary").pack(side="right")
        self._button(buttons, "Close Vita3K", lambda: choose(True)).pack(side="right", padx=(0, 8))
        dialog.protocol("WM_DELETE_WINDOW", lambda: choose(False))
        dialog.bind("<Escape>", lambda _event: choose(False))
        dialog.lift()
        self._question_dialog, self._question_asked = dialog, question

    def _cancel_inspection(self) -> None:
        if self._job:
            try:
                self._job.cancel()
            except OSError as exc:
                self._set_status(f"Could not cancel inspection: {exc}")
                return
            self.cancel_button.config(state="disabled")
            self._set_status(self._job.stopping_status() if isinstance(self._job, EmulatorJob)
                             else f"Canceling: {self._job.label.lower()}…")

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
                self._set_status(f"Waiting for inspection worker to exit: {exc}")
                self.root.after(80, lambda: self._poll_task(project))
                return
            self._job = None
            if self._closing:
                self.root.destroy()
                return
            self._show_install_question()
            self._set_busy(False, str(exc))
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
            if build and build.package_path:
                self.store.attach(project, "vpk", build.package_path)
        except (ProjectError, OSError) as exc:
            self._set_busy(False, "Inspection snapshot could not be saved.")
            messagebox.showerror("Inspection failed", str(exc), parent=self.root)
            return
        self._set_busy(False)
        self.selected_report = result["id"]
        self.current_tab = "inspections"
        what = result.get("title") or KIND_LABELS.get(result.get("kind"), "inspection")
        self._set_status(f"Saved {what} snapshot for {result['artifact']['name']}.")
        self._refresh()


def run() -> None:
    root = tk.Tk()
    VitaForgeApp(root)
    root.mainloop()
