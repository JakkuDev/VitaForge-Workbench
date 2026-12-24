"""Rounded buttons for the dialogs, dark scrollbars, and the pictures the main window draws with."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from . import theme as T

ICONS = Path(__file__).with_name("icons")
RADIUS = 8
WHEEL_EVENTS = ("<MouseWheel>", "<Button-4>", "<Button-5>")  # the last two are Linux's
# kind: (fill, fill under the pointer, text). None is the colour of whatever is behind the button.
BUTTONS = {
    "primary": (T.ACCENT, T.ACCENT_HOVER, T.ACCENT_TEXT),
    "secondary": (T.PANEL_ALT, T.PANEL_ALT_HOVER, T.TEXT),
    "ghost": (None, T.PANEL_ALT, T.ACCENT),
}


def _blend(front: str, back: str, amount: float) -> str:
    pairs = [(int(front[i:i + 2], 16), int(back[i:i + 2], 16)) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(a * amount + b * (1 - amount)):02x}" for a, b in pairs)


def disabled_fill() -> str:
    return _blend(T.PANEL_ALT, T.WELL, .3)


def _coverage(x: int, y: int, size: int, radius: float, inset: float = 0) -> float:
    """How much of a pixel lies inside a rounded square, which is what makes its corners look smooth."""
    steps, low, high = 4, inset + radius, size - inset - radius
    inside = 0
    for i in range(steps):
        for j in range(steps):
            px, py = x + (i + .5) / steps, y + (j + .5) / steps
            dx, dy = px - min(max(px, low), high), py - min(max(py, low), high)
            inside += dx * dx + dy * dy <= radius * radius
    return inside / steps ** 2


class Look:
    """The styles of one Tk window. Tk forgets an image nobody holds, so they are kept here."""

    def __init__(self, root: tk.Misc):
        self.root = root
        self.style = ttk.Style(root)
        self.images: dict[object, tk.PhotoImage] = {}
        self.made: set[str] = set()

    @classmethod
    def of(cls, widget: tk.Misc) -> "Look":
        root = widget._root()
        if not hasattr(root, "vitaforge_look"):
            root.vitaforge_look = cls(root)
        return root.vitaforge_look

    def icon(self, name: str) -> tk.PhotoImage:
        if ("icon", name) not in self.images:
            self.images["icon", name] = tk.PhotoImage(master=self.root, file=str(ICONS / f"{name}.png"))
        return self.images["icon", name]

    def rounded(self, fill: str, back: str, radius: int = RADIUS, middle: int = 40,
                ring: str | None = None) -> tk.PhotoImage:
        key = (fill, back, radius, middle, ring)
        if key in self.images:
            return self.images[key]
        size = 2 * radius + middle
        image = tk.PhotoImage(master=self.root, width=size, height=size)
        image.put(fill, to=(0, 0, size, size))
        if ring:
            for box in ((0, 0, size, 2), (0, size - 2, size, size), (0, 0, 2, size), (size - 2, 0, size, size)):
                image.put(ring, to=box)
        for x in range(radius):
            for y in range(radius):
                colour = _blend(ring or fill, back, _coverage(x, y, size, radius))
                if ring:
                    colour = _blend(fill, colour, _coverage(x, y, size, radius - 2, 2))
                for px in (x, size - 1 - x):
                    for py in (y, size - 1 - y):
                        image.put(colour, to=(px, py))
        self.images[key] = image
        return image

    def button(self, kind: str, back: str) -> str:
        name = f"{kind}{back[1:]}.VitaForge.TButton"
        if name not in self.made:
            fill, hover, text = BUTTONS[kind]
            fill = fill or back
            off = disabled_fill() if kind != "ghost" else back
            border = f"{name}.border"
            self.style.element_create(
                border, "image", self.rounded(fill, back),
                ("disabled", self.rounded(off, back)),
                ("focus", self.rounded(fill, back, ring=T.TEXT)),
                ("active", self.rounded(hover, back)),
                border=RADIUS, sticky="nsew", padding=0, width=2 * RADIUS, height=2 * RADIUS)
            self.style.layout(name, [(border, {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": ""})]})]})])
            self.style.configure(name, font=T.FONT_BUTTON, foreground=text, padding=(15, 9), anchor="center")
            self.style.map(name, foreground=[("disabled", T.DISABLED), ("!disabled", text)])
            self.made.add(name)
        return name

    def corner(self, fill: str, back: str, radius: int, which: str) -> tk.PhotoImage:
        key = (fill, back, radius, which)
        if key not in self.images:
            image = tk.PhotoImage(master=self.root, width=radius, height=radius)
            rows = [[_blend(fill, back, _coverage(x, y, 4 * radius, radius)) for x in range(radius)] for y in range(radius)]
            if which[0] == "s":
                rows.reverse()
            if which[1] == "e":
                rows = [row[::-1] for row in rows]
            image.put(" ".join("{" + " ".join(row) + "}" for row in rows))
            self.images[key] = image
        return self.images[key]

    def scrollbar(self, back: str, thumb: bool = True) -> str:
        name = f"{'Dark' if thumb else 'Hidden'}{back[1:]}.Vertical.TScrollbar"
        if name not in self.made:
            trough = tk.PhotoImage(master=self.root, width=12, height=40)
            trough.put(back, to=(0, 0, 12, 40))
            self.images[name] = trough
            self.style.element_create(f"{name}.trough", "image", trough, sticky="nsew")
            # A tall picture, because Tk fills the handle by stamping the middle of it over and over.
            self.style.element_create(
                f"{name}.thumb", "image", self.rounded(T.SCROLL_THUMB if thumb else back, back, 5, 60),
                ("active", self.rounded(T.DISABLED if thumb else back, back, 5, 60)), border=5, sticky="nsew",
                width=12, height=24)
            self.style.layout(name, [(f"{name}.trough", {"sticky": "ns", "children": [
                (f"{name}.thumb", {"expand": "1", "sticky": "nsew"})]})])
            self.made.add(name)
        return name


def make_button(parent: tk.Misc, text: str, command, kind: str = "secondary", icon: str | None = None) -> ttk.Button:
    look = Look.of(parent)
    picture = {}
    if icon:  # Tk draws a mesh over a disabled button's icon unless it is given another
        picture = {"image": (look.icon(icon), "disabled", look.icon(icon.split("-")[0] + "-off")), "compound": "left"}
    button = ttk.Button(parent, text=f" {text}" if icon else text, command=command,
                        style=look.button(kind, str(parent.cget("bg"))), cursor="hand2", **picture)
    button.bind("<Return>", lambda _event: button.invoke())
    return button


class DarkScrollbar(ttk.Scrollbar):
    """Keeps its place but draws nothing while everything fits."""

    def __init__(self, parent: tk.Misc, command):
        self.shown = Look.of(parent).scrollbar(str(parent.cget("bg")))
        self.hidden = Look.of(parent).scrollbar(str(parent.cget("bg")), thumb=False)
        super().__init__(parent, orient="vertical", command=command, style=self.hidden)

    def set(self, first, last) -> None:
        super().set(first, last)
        self.configure(style=self.hidden if float(first) <= 0 and float(last) >= 1 else self.shown)


class DarkText(ScrolledText):
    """A scrolling text box whose scrollbar matches the window."""

    def __init__(self, master, **options):
        super().__init__(master, **options)
        self.frame.configure(bg=self.cget("bg"))
        self.vbar.destroy()
        self.vbar = DarkScrollbar(self.frame, self.yview)
        # Named by its path: used as an option value, a ScrolledText stands for the frame around it.
        self.vbar.pack(side="right", fill="y", before=self._w)
        self.configure(yscrollcommand=self.vbar.set)


def show_dialog(dialog: tk.Toplevel, root: tk.Misc) -> None:
    """Show a dialog that was made withdrawn, once it is finished: in the middle of the window, already full size."""
    dialog.update_idletasks()
    width = max(dialog.winfo_reqwidth(), dialog.winfo_width())
    height = max(dialog.winfo_reqheight(), dialog.winfo_height())
    x = max(0, root.winfo_rootx() + (root.winfo_width() - width) // 2)
    y = max(0, root.winfo_rooty() + (root.winfo_height() - height) // 3)
    dialog.geometry(f"+{x}+{y}")
    dialog.deiconify()
