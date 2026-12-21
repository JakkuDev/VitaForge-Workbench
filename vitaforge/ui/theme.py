"""Shared visual constants for the Tkinter workbench."""

BG = "#101722"
SIDEBAR = "#0b121b"
PANEL = "#162333"
PANEL_ALT = "#203247"
BORDER = "#2a4058"
TEXT = "#e6eef7"
MUTED = "#93a8bf"
ACCENT = "#70e4cb"
ACCENT_TEXT = "#0b2523"
ACCENT_DIM = "#193b3c"

BLOCKER = "#ff8585"
BLOCKER_BG = "#3a2028"
WARNING = "#ffd08a"
WARNING_BG = "#392f1f"
INFO = "#9bcaff"
INFO_BG = "#1d3148"
SUCCESS = "#70e4cb"
SUCCESS_BG = "#173b39"
EXPERIMENTAL = "#d2b4ff"
EXPERIMENTAL_BG = "#312641"
UNSUPPORTED = "#ff9f9f"
UNSUPPORTED_BG = "#3a2328"
UNKNOWN = "#b4c1d0"
UNKNOWN_BG = "#273444"

FONT = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI", 15, "bold")
FONT_BRAND = ("Segoe UI", 22, "bold")
FONT_SECTION = ("Segoe UI", 12, "bold")
FONT_MONO = ("Consolas", 10)

LEVEL_COLOURS = {
    "supported": (SUCCESS, SUCCESS_BG),
    "experimental": (EXPERIMENTAL, EXPERIMENTAL_BG),
    "unsupported": (UNSUPPORTED, UNSUPPORTED_BG),
    "unknown": (UNKNOWN, UNKNOWN_BG),
}
SEVERITY_COLOURS = {
    "blocker": (BLOCKER, BLOCKER_BG),
    "warning": (WARNING, WARNING_BG),
    "info": (INFO, INFO_BG),
    "pass": (SUCCESS, SUCCESS_BG),
}
