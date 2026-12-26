"""The window that changes what a drafted game's buttons, sticks and touch screen do."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path

from ..core import controls
from ..core.projects import atomic_write_text
from . import theme as T
from .widgets import make_button, show_dialog

OWN = "The game's own controls"
STICKS = {"": "D-pad", "stick ": "Left stick", "right stick ": "Right stick"}
# Each button's row and column.
PLACES = {"cross": (0, 2), "circle": (1, 2), "square": (2, 2), "triangle": (3, 2), "start": (4, 2), "select": (5, 2),
          "l": (3, 0), "r": (4, 0)}


class ControlsDialog:
    """Edits a draft's settings.txt. The next build puts it in the package."""

    def __init__(self, root: tk.Misc, settings: Path, game: str, saved):
        self.path, self.saved = settings, saved
        found = controls.read_settings(settings.read_text(encoding="utf-8"))
        self.values = {name: found.get(name, controls.KEYBOARD[name]) for name in controls.INPUTS}
        self.values |= {"controls": found.get("controls", "off"), "touch": found.get("touch", "click"),
                        "pointer speed": found.get("pointer speed", "5")}
        self.before = dict(self.values)
        self.buttons: dict[str, tk.Widget] = {}

        self.window = tk.Toplevel(root, bg=T.PANEL)
        self.window.withdraw()
        self.window.title("Change controls")
        self.window.transient(root)
        self.window.resizable(False, False)
        body = tk.Frame(self.window, bg=T.PANEL)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        self._label(body, f"Controls for {game}", T.FONT_SECTION).pack(fill="x")
        self._label(body, "Choose the kind of game to start from, then change any button you like. Changes are used "
                          "the next time you build the package.").pack(fill="x", pady=(8, 12))

        top = tk.Frame(body, bg=T.PANEL)
        top.pack(fill="x", pady=(0, 10))
        top.columnconfigure(0, minsize=110)
        self._row(top, 0, 0, "Kind of game", "kind", self._kind_menu)
        grid = tk.Frame(body, bg=T.PANEL)
        grid.pack(fill="x")
        for column in (0, 2):
            grid.columnconfigure(column, minsize=110)
            grid.columnconfigure(column + 1, minsize=190)
        for index, (prefix, name) in enumerate(STICKS.items()):
            self._row(grid, index, 0, name, prefix, lambda menu, prefix=prefix: self._direction_menu(menu, prefix))
        self._row(grid, 5, 0, "Touch screen", "touch", self._touch_menu)
        self._row(grid, 6, 0, "Pointer speed", "pointer speed", self._speed_menu)
        for name, (row, column) in PLACES.items():
            self._row(grid, row, column, controls.INPUTS[name], name,
                      lambda menu, name=name: self._action_menu(menu, name))

        self.problem = self._label(body, "", colour=T.BLOCKER)
        self.problem.pack(fill="x", pady=(8, 0))
        foot = tk.Frame(body, bg=T.PANEL)
        foot.pack(fill="x", pady=(8, 0))
        make_button(foot, "Save", self.save, kind="primary").pack(side="right")
        make_button(foot, "Cancel", self.window.destroy).pack(side="right", padx=(0, 8))
        self._show()
        self.window.bind("<Escape>", lambda _event: self.window.destroy())
        show_dialog(self.window, root)
        self.window.grab_set()

    @staticmethod
    def _label(parent, text, font=T.FONT, colour=T.TEXT) -> tk.Label:
        return tk.Label(parent, text=text, font=font, bg=T.PANEL, fg=colour, justify="left", anchor="w", wraplength=600)

    def _row(self, parent, row: int, column: int, name: str, key: str, fill) -> None:
        self._label(parent, name).grid(row=row, column=column, sticky="w", padx=(0 if column == 0 else 18, 8), pady=3)
        button = make_button(parent, "", lambda: self._open_menu(key, fill))
        button.grid(row=row, column=column + 1, sticky="ew", pady=3)
        self.buttons[key] = button

    def _menu(self, parent) -> tk.Menu:
        return tk.Menu(parent, tearoff=False, bg=T.PANEL_ALT, fg=T.TEXT, activebackground=T.ACCENT,
                       activeforeground=T.ACCENT_TEXT, font=T.FONT, bd=0, relief="flat")

    def _open_menu(self, key: str, fill) -> None:
        menu, button = self._menu(self.window), self.buttons[key]
        fill(menu)
        try:
            menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        finally:
            menu.grab_release()

    def _choice(self, menu: tk.Menu, label: str, values: dict[str, str]) -> None:
        menu.add_command(label=label, command=lambda: self.change(values))

    def _kind_menu(self, menu: tk.Menu) -> None:
        for name, layout in controls.LAYOUTS.items():
            self._choice(menu, name, {**layout, "controls": "keys"})
        self._choice(menu, OWN, {"controls": "off"})

    def _direction_menu(self, menu: tk.Menu, prefix: str) -> None:
        for name in controls.DIRECTIONS:
            self._choice(menu, name, controls.set_direction(prefix, name))

    def _touch_menu(self, menu: tk.Menu) -> None:
        self._choice(menu, "Clicks", {"touch": "click"})
        self._choice(menu, "Left to the game", {"touch": "off"})

    def _speed_menu(self, menu: tk.Menu) -> None:
        for speed in range(1, 11):
            self._choice(menu, str(speed), {"pointer speed": str(speed)})

    def _action_menu(self, menu: tk.Menu, name: str) -> None:
        groups = {"Mouse": [], "Letters": [], "Numbers": [], "F keys": [], "Other keys": []}
        for action in controls.ACTIONS[1:]:
            group = ("Mouse" if action in controls.MOUSE_ACTIONS else "Letters" if len(action) == 1 and action.isalpha()
                     else "Numbers" if action.isdigit() else "F keys" if action[1:].isdigit() else "Other keys")
            groups[group].append(action)
        for group, actions in groups.items():
            inner = self._menu(menu)
            for action in actions:
                self._choice(inner, action, {name: action})
            menu.add_cascade(label=group, menu=inner)
        self._choice(menu, "Nothing", {name: "none"})

    def change(self, values: dict[str, str]) -> None:
        self.values |= values
        self._show()

    def _show(self) -> None:
        own = self.values["controls"].lower() == "off"
        layout = {name: self.values[name].lower() for name in controls.INPUTS}
        kind = next((name for name, preset in controls.LAYOUTS.items()
                     if {key: value.lower() for key, value in preset.items()} == layout), "Your own mix")
        shown = {"kind": OWN if own else kind, "pointer speed": self.values["pointer speed"],
                 "touch": "Left to the game" if self.values["touch"].lower() == "off" else "Clicks"}
        shown |= {prefix: controls.direction_of(self.values, prefix) or "Mixed" for prefix in STICKS}
        shown |= {name: "Nothing" if self.values[name].lower() == "none" else self.values[name] for name in PLACES}
        for key, button in self.buttons.items():
            idle = own and key not in ("kind", "touch")
            button.configure(text=f"{shown[key]}  ▾")
            button.state(["disabled" if idle else "!disabled"])

    def save(self) -> None:
        changed = {name: value for name, value in self.values.items() if value != self.before[name]}
        try:
            if changed:
                now = self.path.read_text(encoding="utf-8")  # it may have been edited since the window opened
                atomic_write_text(self.path, controls.change_settings(now, changed))
        except (OSError, ValueError) as exc:
            self.problem.config(text=f"Could not save: {exc}")
            return
        self.window.destroy()
        self.saved(bool(changed))
