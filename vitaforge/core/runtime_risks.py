"""Static checks for SDL2 code that builds for Vita and then misbehaves when it runs.

The vendored ps-vita-porter scanner answers "can this be built?". These rules cover failures that
only showed up while testing a real SDL_Renderer port, so a user hears about them before the first
build. They are text heuristics: each finding names its call sites so it can be checked by hand.

Evidence for each rule: SDL 2.32 (src/render/vitagxm, src/video/vita), Vita3K master
(renderer/vulkan/surface_cache.h) and the LBreakoutHD 1.2.4 emulator run of 2026-12-23.
"""
from __future__ import annotations

import re
from pathlib import Path

from vita_porter import scan

from .limits import Limits

_RENDERER = re.compile(r"\bSDL_Create(?:WindowAnd)?Renderer\b")
_KEY_EVENTS = re.compile(r"\bSDL_KEY(?:DOWN|UP)\b")
# Button events, or polling the pad state directly.
_PAD_EVENTS = re.compile(
    r"\bSDL_(?:JOY|CONTROLLER)BUTTON(?:DOWN|UP)\b|\bSDL_(?:Joystick|GameController)GetButton\b")

# id -> (title, patterns with the most telling first, what happens, what to do)
_CALL_RULES = {
    "render-targets": (
        "render targets",
        (
            # Where targets are made, then where one is selected (restoring NULL/0 is not counted).
            re.compile(r"\bSDL_CreateTexture\s*\([^;]*?\bSDL_TEXTUREACCESS_TARGET\b"),
            re.compile(r"\bSDL_SetRenderTarget\s*\(\s*[^,;]+,\s*(?!\s*(?:NULL|nullptr|0)\s*\))"),
        ),
        "Draws into render-target textures. Vita3K keeps at most 64 colour surfaces and, with surface sync "
        "off (its default), older targets lose their contents, which can blank unrelated graphics. Many "
        "target draws without presenting a frame also overflowed the GXM vertex pool.",
        "Do not create one target per label or list entry: compose on the CPU into static textures, "
        "or reuse one target and draw only what is visible.",
    ),
    "screen-readback": (
        "screen readback",
        (re.compile(r"\bSDL_RenderReadPixels\b"),),
        "Reads rendered pixels back. SDL's Vita renderer can only read the screen, not a render target, "
        "and Vita3K with surface sync off returned black.",
        "Draw dimming and shadows with blending, or compose them on the CPU.",
    ),
    "text-input": (
        "text entry",
        (re.compile(r"\bSDL_StartTextInput\b"),),
        "Opens text entry. The Vita system keyboard starts empty and returns the whole string at once.",
        "Replace the old value with the returned text instead of appending characters, and ignore a "
        "button press left over from closing the keyboard.",
    ),
}
_KEYS_ONLY = (
    "Handles keyboard events and no gamepad buttons, so the Vita's buttons only work here if they are translated to keys.",
    "If the game has no Vita build, Build package does this for you: the D-pad types the arrow keys, Cross types Space "
    "and so on. Then test each screen, because one made for a mouse needs touch instead. If the game has its own Vita "
    "build, the buttons must be translated in its code.",
)
_PAD_FIX = "Translate pad buttons to the keys the game already handles, or add button handling to each screen."
# Weaker evidence: real projects often poll the pad in one file and pass it on to the others.
_PAD_ELSEWHERE = (
    "Gamepad buttons are read in {}, while these files only handle keyboard events. That is fine if pad "
    "input reaches them another way; check each screen they drive."
)


def check(root: Path, limits: Limits) -> list[dict]:
    """Return runtime risks for an SDL_Renderer source tree, or [] when it does not use one."""
    budget = scan.ReadBudget(root, limits.max_source_read_bytes)
    hits = scan.Hits()
    renderer = False
    keys_only: list[tuple[str, int]] = []
    pad_file = None
    for path in sorted(scan.walk(root, set(), limits.max_source_entries)):
        if path.suffix.lower() not in scan.C_EXT:
            continue
        # A file too large or unreadable is passed over here; the source scan is what lists it.
        text = scan.strip_comments(scan.read(path, budget, limits.max_source_file_bytes, scan.Skipped(root)))
        name = path.relative_to(root).as_posix()
        renderer = renderer or bool(_RENDERER.search(text))
        for rule, (_, patterns, _, _) in _CALL_RULES.items():
            for rank, pattern in enumerate(patterns):
                hits.add(f"{rule}:{rank}", name, text, pattern)
        keyboard = _KEY_EVENTS.search(text)
        if _PAD_EVENTS.search(text):
            pad_file = pad_file or name
        elif keyboard:
            keys_only.append((name, text.count("\n", 0, keyboard.start()) + 1))
    if not renderer:
        return []

    risks = []
    for rule, (title, patterns, risk, fix) in _CALL_RULES.items():
        keys = [f"{rule}:{rank}" for rank in range(len(patterns))]
        count = sum(hits.count[key] for key in keys)
        if count:
            where = [place for key in keys for place in hits.where.get(key, [])]
            risks.append({"id": rule, "title": title, "severity": "warning", "count": count,
                          "where": list(dict.fromkeys(where))[:3], "risk": risk, "fix": fix})
    if keys_only:
        risks.append({
            "id": "keyboard-only-screens", "title": "keyboard-only screens",
            "severity": "info" if pad_file else "warning", "count": len(keys_only),
            "where": [f"{name}:{line}" for name, line in keys_only[:3]],
            "risk": _PAD_ELSEWHERE.format(pad_file) if pad_file else _KEYS_ONLY[0],
            "fix": _PAD_FIX if pad_file else _KEYS_ONLY[1],
        })
    return risks


def describe(risk: dict) -> str:
    more = risk["count"] - len(risk["where"])
    where = ", ".join(risk["where"]) + (f" and {more} more" if more > 0 else "")
    return f"{risk['risk']}\nFix: {risk['fix']}\nSeen at: {where}"
