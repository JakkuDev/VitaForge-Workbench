"""Recipes: how one game names its images, and what to do with each kind."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

RECIPES = Path(__file__).resolve().parent / "recipes"
MAX_RECIPE_BYTES = 256 * 1024

BLENDS = ("alpha", "additive", "half-additive", "premultiplied")
FORMATS = ("auto", "dxt1", "dxt5", "rgba8")
DEFAULT_PATTERN = "(?P<name>.+)"
_GROUPS = {"name", "frame", "blend", "variant", "keep"}


class RecipeError(ValueError):
    """A recipe is missing or malformed."""


@dataclass(frozen=True)
class Rule:
    match: tuple[str, ...] = ("*",)
    scale: float = 1.0
    format: str = "auto"
    pack: str = "own"      # "own": one set of sheets per image; "shared": many images on each sheet
    load: str = "start"    # "start" or "demand": only used to add up memory in the report


@dataclass(frozen=True)
class ImageName:
    name: str
    frame: int = 0
    blend: str = "alpha"
    keep: bool = False     # the author asked for this image never to be shrunk


@dataclass(frozen=True)
class Recipe:
    name: str = "Plain images"
    alpha: str = "straight"
    sheet: int = 2048
    exclude: tuple[str, ...] = ()
    blend: dict[str, str] = field(default_factory=dict)
    rules: tuple[Rule, ...] = ()
    pattern: re.Pattern = re.compile(DEFAULT_PATTERN)

    def excluded(self, relative: str) -> bool:
        return any(fnmatchcase(relative, glob) for glob in self.exclude)

    def rule_for(self, relative: str) -> Rule:
        """The first rule that matches a path such as "ship/hawk.png". "*" also crosses folders."""
        for rule in self.rules:
            if any(fnmatchcase(relative, glob) for glob in rule.match):
                return rule
        return Rule()

    def parse(self, stem: str) -> ImageName:
        """Split a path without its extension into the image's name, frame number and markers."""
        found = self.pattern.fullmatch(stem)
        if not found:
            return ImageName(stem)
        part = {key: value or "" for key, value in found.groupdict().items()}
        blend = part.get("blend", "")
        return ImageName(
            part["name"] + part.get("variant", ""),
            int(part.get("frame") or 0),
            self.blend.get(blend[:1], "alpha"),
            bool(part.get("keep")),
        )


def _choice(value, allowed, what: str):
    if value not in allowed:
        raise RecipeError(f"{what} must be one of: {', '.join(allowed)}.")
    return value


def _strings(value, what: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise RecipeError(f"{what} must be a list of text patterns.")
    return tuple(value)


def _known(table: dict, allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise RecipeError(f"Unknown setting in {where}: {', '.join(unknown)}.")


def _rule(table, number: int) -> Rule:
    where = f"rule {number}"
    if not isinstance(table, dict):
        raise RecipeError(f"{where} must be a [[rule]] table.")
    _known(table, {"match", "scale", "format", "pack", "load"}, where)
    scale = table.get("scale", 1.0)
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not 0 < scale <= 1:
        raise RecipeError(f"scale in {where} must be above 0 and at most 1.")
    return Rule(
        _strings(table.get("match", ["*"]), f"match in {where}"),
        float(scale),
        _choice(table.get("format", "auto"), FORMATS, f"format in {where}"),
        _choice(table.get("pack", "own"), ("own", "shared"), f"pack in {where}"),
        _choice(table.get("load", "start"), ("start", "demand"), f"load in {where}"),
    )


def parse_recipe(text: str) -> Recipe:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RecipeError(f"The recipe is not valid TOML: {exc}") from exc
    _known(data, {"name", "alpha", "sheet", "exclude", "pattern", "blend", "rule"}, "the recipe")
    name = data.get("name", "Unnamed recipe")
    if not isinstance(name, str):
        raise RecipeError("name must be text.")
    sheet = data.get("sheet", 2048)
    if sheet not in (256, 512, 1024, 2048, 4096):
        raise RecipeError("sheet must be 256, 512, 1024, 2048 or 4096.")
    try:
        pattern = re.compile(data.get("pattern", DEFAULT_PATTERN))
    except (re.error, TypeError) as exc:
        raise RecipeError(f"pattern is not a valid regular expression: {exc}") from exc
    if "name" not in pattern.groupindex or set(pattern.groupindex) - _GROUPS:
        raise RecipeError(f"pattern needs a (?P<name>...) group and may only use: {', '.join(sorted(_GROUPS))}.")
    blend = data.get("blend", {})
    if not isinstance(blend, dict):
        raise RecipeError("blend must be a table.")
    for marker, meaning in blend.items():
        _choice(meaning, BLENDS, f'blend "{marker}"')
    alpha = _choice(data.get("alpha", "straight"), ("straight", "premultiplied"), "alpha")
    if alpha == "straight" and set(blend.values()) - {"alpha"}:
        raise RecipeError('Blend markers need alpha = "premultiplied".')
    rules = data.get("rule", [])
    if not isinstance(rules, list):
        raise RecipeError("rules must be written as [[rule]].")
    return Recipe(
        name, alpha, sheet, _strings(data.get("exclude", []), "exclude"), blend,
        tuple(_rule(table, number) for number, table in enumerate(rules, 1)), pattern,
    )


def bundled() -> list[str]:
    return sorted(path.stem for path in RECIPES.glob("*.toml"))


def load_recipe(choice: str) -> Recipe:
    """Load a bundled recipe by name, or a recipe file by path."""
    path = RECIPES / f"{choice}.toml" if choice in bundled() else Path(choice)
    try:
        if path.stat().st_size > MAX_RECIPE_BYTES:
            raise RecipeError("The recipe file is too large.")
        return parse_recipe(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        raise RecipeError(f"Could not read the recipe {choice!r}. Bundled recipes: {', '.join(bundled())}.") from exc
