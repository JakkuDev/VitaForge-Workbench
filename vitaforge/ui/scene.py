"""The main window, drawn as one picture.

Windows paints every Tk widget separately, so a page made of a hundred of them appears in pieces. Here the page is
items on one canvas, which Tk composes out of sight and puts on the screen in one go. Buttons are items too, so
this file also gives them what a widget has: pointer and keyboard handling, a disabled look and a focus ring.
"""
from __future__ import annotations

import bisect
import re
import tkinter as tk
from contextlib import contextmanager
from tkinter import font as tkfont

from . import theme as T
from .widgets import BUTTONS, RADIUS, WHEEL_EVENTS, Look, disabled_fill

THUMB = 10
# Where a long name or path may be split: after a separator, or before an ending such as .vpk.
NAME_PARTS = re.compile(r"\.[^-_./\\\s]+|[^-_./\\\s]*[-_/\\\s]+|[^-_./\\\s]+|\.")


class Target:
    """Something to press. `name` stays the same when the page is drawn again, which is how focus is kept."""

    def __init__(self, scene: "Scene", name: str, text: str, box: tuple, command, enabled: bool = True, kind: str = "row"):
        self.scene, self.name, self.text, self.command, self.enabled, self.kind = scene, name, text, command, enabled, kind
        self.home, self.area, self.order = box, scene.area, scene.order
        self.tag = f"target-{len(scene.targets)}"
        self.hover = False
        self.paint = lambda: None

    @property
    def box(self) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = self.home
        shift = self.area.offset if self.area else 0
        return x0, y0 - shift, x1, y1 - shift

    @property
    def focused(self) -> bool:
        return self.scene.focused == self.name and self.scene.keyboard

    def invoke(self) -> None:
        if self.enabled:
            self.command()


class Thumb:
    """A scrollbar's handle. It draws nothing while everything fits."""

    def __init__(self, scene: "Scene", name: str, box: tuple, back: str, move):
        self.scene, self.tag, self.box, self.back, self.move = scene, f"thumb-{name}", box, back, move
        self.first, self.last, self.grabbed = 0.0, 1.0, 0.0
        scene.tag_bind(self.tag, "<ButtonPress-1>", self.grab)
        scene.tag_bind(self.tag, "<B1-Motion>", self.drag)

    def set(self, first, last) -> None:
        self.first, self.last = float(first), float(last)
        self.draw()

    def span(self) -> tuple[float, float]:
        """The handle's length and how far it can travel. A long page still gets a handle big enough to grab."""
        _, y0, _, y1 = self.box
        length = max(28.0, (self.last - self.first) * (y1 - y0))
        return length, max(1.0, y1 - y0 - length)

    def draw(self) -> None:
        self.scene.delete(self.tag)
        shown = self.last - self.first
        if shown >= 1 or self.box[3] - self.box[1] < 30:
            return
        length, travel = self.span()
        top = self.box[1] + travel * self.first / (1 - shown)
        self.scene.rounded((self.box[0], top, self.box[0] + THUMB, top + length), T.SCROLL_THUMB, self.back, 5,
                           (self.tag, *self.scene.tags))

    def grab(self, event) -> None:
        self.grabbed = event.y - self.span()[1] * self.first / max(1e-9, 1 - self.last + self.first)

    def drag(self, event) -> None:
        shown = self.last - self.first
        self.move(min(1.0, max(0.0, (event.y - self.grabbed) / self.span()[1])) * (1 - shown))


class Area:
    """Part of the window whose items scroll. What must not show outside it is drawn over by a cover."""

    def __init__(self, scene: "Scene", name: str, box: tuple, back: str):
        self.scene, self.name, self.box, self.height = scene, name, box, 0.0
        self.offset = 0.0
        self.tag = f"area-{name}"
        self.thumb = Thumb(scene, name, (box[2] - THUMB, box[1], box[2], box[3]), back,
                           lambda first: self.scroll_to(first * self.height))

    def finish(self, bottom: float, offset: float) -> None:
        """Everything is drawn, down to `bottom`: go back to where this area was scrolled to."""
        self.height = max(1.0, bottom - self.box[1])
        self.scroll_to(offset, force=True)

    def scroll_to(self, offset: float, force: bool = False) -> None:
        view = self.box[3] - self.box[1]
        offset = round(min(max(0.0, offset), max(0.0, self.height - view)))
        if offset == self.offset and not force:
            return
        self.scene.move(self.tag, 0, self.offset - offset)
        self.offset = offset
        self.scene.offsets[self.name] = offset
        self.thumb.set(offset / self.height, min(1.0, (offset + view) / self.height))
        self.scene.tag_raise("cover")

    def reveal(self, target: Target) -> None:
        top, bottom = target.home[1], target.home[3]
        if top - self.offset < self.box[1]:
            self.scroll_to(top - self.box[1] - 8)
        elif bottom - self.offset > self.box[3]:
            self.scroll_to(bottom - self.box[3] + 8)


class Scene(tk.Canvas):
    def __init__(self, root: tk.Misc):
        super().__init__(root, bg=T.BG, highlightthickness=0, bd=0, takefocus=1)
        self.look = Look.of(self)
        self.fonts: dict[tuple, tkfont.Font] = {}
        self.targets: dict[str, Target] = {}
        self.areas: dict[str, Area] = {}
        self.offsets: dict[str, float] = {}
        self.tags: tuple[str, ...] = ()
        self.area: Area | None = None
        self.order = 0
        self.focused: str | None = None
        self.keyboard = False  # the ring is for people using the keyboard, not after a click
        self.after_last: tk.Misc | None = None  # a widget on the page, reached by Tab after the last target
        self.pressed: str | None = None
        for keys, step in (("<Tab>", 1), ("<Shift-Tab>", -1), ("<ISO_Left_Tab>", -1)):
            try:
                self.bind(keys, lambda _event, step=step: self.move_focus(step))
            except tk.TclError:
                pass  # the last is only known to Linux
        for keys in ("<Return>", "<space>"):
            self.bind(keys, self._press_focused)
        for name in WHEEL_EVENTS:
            self.bind(name, self._wheel)
        self.bind("<FocusOut>", lambda _event: self.show_ring(False))
        self.bind("<ButtonPress-1>", self._clicked)
        self.bind("<ButtonRelease-1>", self._released)
        self.bind("<Motion>", self._moved)
        self.bind("<Leave>", self._moved)

    # ------------------------------------------------------------------ drawing

    def start(self) -> None:
        """Begin the page again. Items tagged "keep" stay: they hold widgets, which would blink."""
        self.delete("!keep")
        self.targets, self.areas = {}, {}
        self.configure(cursor="")

    def finish(self) -> None:
        self.tag_raise("cover")
        if self.focused not in self.targets:
            self.focused = None

    @contextmanager
    def group(self, *tags: str, order: int | None = None, area: Area | None = None):
        before = self.tags, self.order, self.area
        self.tags = (*self.tags, *tags, *((area.tag,) if area else ()))
        self.order = self.order if order is None else order
        self.area = area or self.area
        try:
            yield
        finally:
            self.tags, self.order, self.area = before

    @contextmanager
    def scrolling(self, name: str, box: tuple, back: str):
        area = self.areas[name] = Area(self, name, box, back)
        with self.group(area=area):
            yield area

    def font(self, spec: tuple) -> tkfont.Font:
        if spec not in self.fonts:
            self.fonts[spec] = tkfont.Font(root=self, font=spec)
        return self.fonts[spec]

    def width_of(self, text: str, spec: tuple) -> int:
        return self.font(spec).measure(text)

    def line(self, spec: tuple) -> int:
        return self.font(spec).metrics("linespace")

    def text(self, x: float, y: float, text: str, spec: tuple = T.FONT, colour: str = T.TEXT, width: float = 0,
             tags: tuple = ()) -> float:
        """Write text, wrapped at `width`, and return where it ends."""
        item = self.create_text(x, y, text=text, font=self.font(spec), fill=colour, anchor="nw",
                                width=max(0, int(width)), tags=("text", *self.tags, *tags))
        box = self.bbox(item)
        return box[3] if box else y

    def height_of(self, text: str, spec: tuple, width: float) -> float:
        item = self.create_text(0, 0, text=text, font=self.font(spec), anchor="nw", width=max(0, int(width)))
        box = self.bbox(item)
        self.delete(item)
        return box[3] - box[1] if box else 0

    def split_name(self, name: str, spec: tuple, width: float) -> str:
        """Break a long file name or path into lines at its separators, where the parts are short enough."""
        lines, current = [], ""
        for part in NAME_PARTS.findall(name):
            if current and self.width_of((current + part).rstrip(), spec) > width:
                lines.append(current)
                current = ""
            current += part
        return "\n".join([*lines, current])

    def wrap(self, text: str, spec: tuple, width: float) -> list[str]:
        """The lines `text` takes up at `width`. A word that is too long for a line is broken."""
        lines = []
        for paragraph in text.split("\n"):
            current = ""
            for word in re.findall(r"\s*\S+", paragraph):
                if current and self.width_of(current + word, spec) > width:
                    lines.append(current)
                    current, word = "", word.lstrip()
                most = max(1, int(width))  # letters that can fit, so that a very long word is not measured whole
                while len(word) > 1 and self.width_of(word[:most + 1], spec) > width:
                    fits = max(1, bisect.bisect_right(range(1, min(len(word), most) + 1), width,
                                                      key=lambda n, word=word: self.width_of(word[:n], spec)))
                    lines.append(word[:fits])
                    word = word[fits:]
                current += word
            lines.append(current)
        return lines

    def shorten(self, text: str, spec: tuple, width: float) -> str:
        text = " ".join(text.split())
        if self.width_of(text, spec) <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            low, high = (middle, high) if self.width_of(text[:middle] + "…", spec) <= width else (low, middle - 1)
        return text[:low].rstrip() + "…"

    def rect(self, box: tuple, fill: str, tags: tuple = ()) -> int:
        return self.create_rectangle(*box, fill=fill, width=0, tags=(*self.tags, *tags))

    def rounded(self, box: tuple, fill: str, back: str, radius: int = RADIUS, tags: tuple | None = None) -> None:
        x0, y0, x1, y1 = (round(value) for value in box)
        tags = self.tags if tags is None else tags
        self.create_rectangle(x0 + radius, y0, x1 - radius, y1, fill=fill, width=0, tags=tags)
        self.create_rectangle(x0, y0 + radius, x1, y1 - radius, fill=fill, width=0, tags=tags)
        for corner, x, y in (("nw", x0, y0), ("ne", x1, y0), ("sw", x0, y1), ("se", x1, y1)):
            self.create_image(x, y, anchor=corner, image=self.look.corner(fill, back, radius, corner), tags=tags)

    def icon(self, name: str, x: float, y: float, tags: tuple = ()) -> None:
        self.create_image(round(x), round(y), anchor="nw", image=self.look.icon(name), tags=(*self.tags, *tags))

    # ------------------------------------------------------------------ things to press

    def button_width(self, text: str, icon: str | None = None) -> int:
        return self.width_of(text, T.FONT_BUTTON) + 30 + (24 if icon else 0)

    def button_height(self) -> int:
        return self.line(T.FONT_BUTTON) + 19

    def button(self, name: str, x: float, y: float, text: str, command, kind: str = "secondary", icon: str | None = None,
               width: float | None = None, enabled: bool = True, back: str = T.BG) -> Target:
        width = width or self.button_width(text, icon)
        x, y, width = round(x), round(y), round(width)
        box = (x, y, x + width, y + self.button_height())
        target = self._add(Target(self, name, text, box, command, enabled, kind))
        fill, hover, colour = BUTTONS[kind]
        shape = f"{target.tag}-shape"
        place = self.tags

        def paint():
            self.delete(shape)
            face = (disabled_fill() if kind != "ghost" else back) if not enabled else (
                hover if target.hover else fill or back)
            edges, (left, top, right, bottom) = back, target.box
            if target.focused:
                self.rounded((left - 2, top - 2, right + 2, bottom + 2), T.TEXT, back, RADIUS + 2, (shape, *place))
                edges = T.TEXT
            self.rounded(target.box, face, edges, tags=(shape, *place))
            self.tag_lower(shape, f"{target.tag}-label")

        left = x + (width - self.button_width(text, icon)) / 2 + 15
        label = f"{target.tag}-label"
        if icon:
            size = self.look.icon(icon).height()
            self.icon(icon if enabled else icon.split("-")[0] + "-off", left, y + (box[3] - y - size) / 2,
                      (label,))
            left += 24
        self.text(left, y + (box[3] - y - self.line(T.FONT_BUTTON)) / 2, text, T.FONT_BUTTON,
                  colour if enabled else T.DISABLED, tags=(label,))
        target.paint = paint
        paint()
        return target

    def region(self, name: str, text: str, box: tuple, command) -> Target:
        """Make everything already drawn inside `box` one thing to press."""
        target = self._add(Target(self, name, text, tuple(round(value) for value in box), command))
        ring, place = f"{target.tag}-ring", self.tags

        def paint():
            self.delete(ring)
            if target.focused:
                left, top, right, bottom = target.box
                self.create_rectangle(left + 1, top + 1, right - 1, bottom - 1, outline=T.TEXT, width=2,
                                      tags=(ring, *place))
                self.tag_raise("cover")
        target.paint = paint
        paint()
        return target

    def _add(self, target: Target) -> Target:
        self.targets[target.name] = target
        return target

    def _moved(self, event) -> None:
        under = self.target_at(event.x, event.y)
        under = under if under and under.enabled else None
        for target in self.targets.values():
            if target.hover != (target is under):
                target.hover = target is under
                target.paint()
        self.configure(cursor="hand2" if under else "")

    def target_at(self, x: float, y: float) -> Target | None:
        """The target under a point, leaving out what is scrolled out of sight."""
        for target in self.targets.values():
            x0, y0, x1, y1 = target.box
            view = target.area.box if target.area else (0, 0, self.winfo_width(), self.winfo_height())
            if x0 <= x < x1 and y0 <= y < y1 and view[0] <= x < view[2] and view[1] <= y < view[3]:
                return target
        return None

    def _clicked(self, event) -> None:
        self.focus_set()
        self.show_ring(False)
        target = self.target_at(event.x, event.y)
        self.pressed = target.name if target else None
        self.focused = self.pressed

    def _released(self, event) -> None:
        target, self.pressed, pressed = self.target_at(event.x, event.y), None, self.pressed
        if target and target.name == pressed:
            target.invoke()

    # ------------------------------------------------------------------ keyboard and wheel

    def in_order(self) -> list[Target]:
        return sorted((target for target in self.targets.values() if target.enabled), key=lambda target: target.order)

    def show_ring(self, on: bool) -> None:
        self.keyboard = on
        if self.focused in self.targets:
            self.targets[self.focused].paint()

    def focus_on(self, name: str) -> None:
        self.show_ring(False)
        self.focused = name
        self.show_ring(True)
        target = self.targets[name]
        if target.area:
            target.area.reveal(target)

    def move_focus(self, step: int) -> str:
        names = [target.name for target in self.in_order()]
        position = names.index(self.focused) + step if self.focused in names else (0 if step > 0 else len(names) - 1)
        if not 0 <= position < len(names) and self.after_last is not None:
            self.show_ring(False)
            self.after_last.focus_set()
        elif names:
            self.focus_on(names[position % len(names)])
        return "break"

    def enter_from(self, step: int) -> str:
        """Tab has left the widget on the page: carry on with the first target, or the last."""
        self.focused = None
        self.focus_set()
        return self.move_focus(step)

    def _press_focused(self, _event) -> str:
        if self.focused in self.targets:
            self.targets[self.focused].invoke()
        return "break"

    def _wheel(self, event) -> None:
        for area in self.areas.values():
            x0, y0, x1, y1 = area.box
            if x0 <= event.x < x1 and y0 <= event.y < y1:
                area.scroll_to(area.offset + (-60 if event.num == 4 or event.delta > 0 else 60))
                return
