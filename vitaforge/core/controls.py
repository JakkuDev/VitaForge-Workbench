"""What a drafted game's buttons, sticks and touch screen do: the layouts a draft starts with, how one is chosen from
the game's code, and changing them in the draft's settings.txt. port_runtime/vitaforge_draft.c carries them out."""
from __future__ import annotations

import re

# Each input's name in settings.txt, and what a person calls it.
INPUTS = {
    "up": "D-pad up", "down": "D-pad down", "left": "D-pad left", "right": "D-pad right",
    "stick up": "Left stick up", "stick down": "Left stick down",
    "stick left": "Left stick left", "stick right": "Left stick right",
    "right stick up": "Right stick up", "right stick down": "Right stick down",
    "right stick left": "Right stick left", "right stick right": "Right stick right",
    "cross": "Cross", "circle": "Circle", "square": "Square", "triangle": "Triangle",
    "l": "L", "r": "R", "start": "Start", "select": "Select",
}
MOUSE_ACTIONS = ("Left click", "Right click", "Middle click", "Wheel up", "Wheel down",
                 "Pointer up", "Pointer down", "Pointer left", "Pointer right")
WAYS = ("up", "down", "left", "right")


def _ways(prefix: str, actions: tuple[str, ...]) -> dict[str, str]:
    return {prefix + way: action for way, action in zip(WAYS, actions)}


_ARROWS = ("Up", "Down", "Left", "Right")
_WASD = ("W", "S", "A", "D")
_POINTER = MOUSE_ACTIONS[5:]
_NOTHING = ("none",) * 4

KEYBOARD = {
    **_ways("", _ARROWS), **_ways("stick ", _ARROWS), **_ways("right stick ", _NOTHING),
    "cross": "Space", "circle": "Escape", "square": "Left Ctrl", "triangle": "Left Alt",
    "l": "Left Shift", "r": "Tab", "start": "Return", "select": "P",
}
MOUSE = {
    **_ways("", _POINTER), **_ways("stick ", _POINTER), **_ways("right stick ", _POINTER),
    "cross": "Left click", "circle": "Right click", "square": "Middle click", "triangle": "Space",
    "l": "Wheel down", "r": "Wheel up", "start": "Return", "select": "Escape",
}
BOTH = {**KEYBOARD, **_ways("right stick ", _POINTER), "l": "Right click", "r": "Left click"}
LAYOUTS = {"Keyboard game": KEYBOARD, "Mouse game": MOUSE, "Keyboard and mouse game": BOTH}

_KEY = re.compile(r"\bSDL(?:K|_SCANCODE)_(\w+)")
_KEY_NAMES = {"SPACE": "Space", "RETURN": "Return", "LCTRL": "Left Ctrl", "LALT": "Left Alt", "LSHIFT": "Left Shift",
              "TAB": "Tab", "UP": "Up", "DOWN": "Down", "LEFT": "Left", "RIGHT": "Right", "ESCAPE": "Escape"}
_CLICKS = re.compile(r"\bSDL_(?:MOUSEBUTTONDOWN|MOUSEBUTTONUP|GetMouseState)\b")
# Keys games often use for an action, tried in this order when the game does not read a button's usual key.
_ACTION_KEYS = ("Space", "Left Ctrl", "Left Alt", "Left Shift", "Z", "X", "C", "Tab", "E", "F")
_ACTION_BUTTONS = ("cross", "square", "triangle", "l", "r")


def uses_mouse(code: str) -> bool:
    return bool(_CLICKS.search(code))


def choose(code: str, reads_keys: bool, pointer: bool) -> tuple[str, dict[str, str]]:
    """The layout to start a game with, judged by the keys and clicks its code reads: (its name in LAYOUTS, what each
    input does). "pointer" is whether a pointer can be drawn for this game."""
    read = {_KEY_NAMES.get(name.upper(), name.upper()) for name in _KEY.findall(code)}
    moves = read & set(_ARROWS)
    mouse = pointer and uses_mouse(code)
    # Up and Down alone are often a menu's. A and D alone may be a mouse game's shortcuts.
    letters = not read >= {"Left", "Right"} and read >= {"A", "D"} and (not mouse or bool(read & {"W", "S", "Space"}))
    if mouse and not (moves or letters):
        return "Mouse game", dict(MOUSE)
    kind = "Keyboard and mouse game" if mouse else "Keyboard game"
    layout = dict(LAYOUTS[kind])
    if letters:
        layout |= {**_ways("", _WASD), **_ways("stick ", _WASD)}
    if reads_keys and read:  # a button typing a key the game never reads does nothing: find it one the game does
        if mouse and "Space" not in read:
            layout["cross"] = "Left click"
        idle = [name for name in _ACTION_BUTTONS if layout[name] in _ACTION_KEYS and layout[name] not in read]
        taken = {action for name, action in layout.items() if name not in idle}
        spare = [key for key in _ACTION_KEYS if key in read and key not in taken]
        layout |= dict(zip(idle, spare))
    return kind, layout


# ---------------------------------------------------------------- settings.txt, read as vitaforge_draft.c reads it

_LINE = re.compile(r"^(\ufeff?[ \t]*)([^#=\s][^=]*?)([ \t]*=[ \t]*)(.*?)([ \t]* #.*)?$")


def read_settings(text: str) -> dict[str, str]:
    """Every setting in the file, by lower-case name. The last line for a name counts."""
    found = {}
    for line in text.splitlines():
        match = _LINE.match(line)
        if match:
            found[match.group(2).lower()] = match.group(4).strip()
    return found


def change_settings(text: str, values: dict[str, str]) -> str:
    """The file with these settings changed. Its other lines and notes stay as they are."""
    end = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    left = dict(values)
    for index in range(len(lines) - 1, -1, -1):
        match = _LINE.match(lines[index])
        if match and match.group(2).lower() in left:
            value = left.pop(match.group(2).lower())
            lines[index] = f"{match.group(1)}{match.group(2)}{match.group(3)}{value}{match.group(5) or ''}"
    lines += [f"{name} = {value}" for name, value in left.items()]
    return end.join(lines) + end


# Key names SDL knows that are worth offering. Any other can be written in settings.txt.
KEYS = (*_ARROWS, "Space", "Return", "Escape", "Tab", "Backspace", "Left Ctrl", "Left Alt", "Left Shift",
        *"ABCDEFGHIJKLMNOPQRSTUVWXYZ", *"0123456789", *(f"F{n}" for n in range(1, 13)),
        "PageUp", "PageDown", "Home", "End", "Insert", "Delete", "Pause", ",", ".", "/", ";", "-", "[", "]")
ACTIONS = ("none", *MOUSE_ACTIONS, *KEYS)

# What the D-pad or a stick can be set to as a whole.
DIRECTIONS = {"Arrow keys": _ARROWS, "W, A, S and D": _WASD, "Pointer": _POINTER, "Nothing": _NOTHING}
_KNOWS_CONTROLS = "touch = click"  # in the added code of drafts whose controls can be changed this way


def direction_of(values: dict[str, str], prefix: str) -> str | None:
    """Which of DIRECTIONS the D-pad ("") or a stick is set to. None if it is a mixture."""
    now = tuple(values.get(prefix + way, KEYBOARD[prefix + way]).lower() for way in WAYS)
    return next((name for name, ways in DIRECTIONS.items() if tuple(way.lower() for way in ways) == now), None)


def set_direction(prefix: str, name: str) -> dict[str, str]:
    return _ways(prefix, DIRECTIONS[name])


def can_change(added_code: str, settings: str) -> bool:
    """Whether a saved draft has controls that change_settings can change: an older one lacks the code for it."""
    return _KNOWS_CONTROLS in added_code and "controls" in read_settings(settings)
