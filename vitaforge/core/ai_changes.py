"""An AI's changes to a game's code, kept apart from the game. Nothing here uses the network or runs anything.

The changed files are in the VitaForge project (ai-fixes/<source>/files/), and a build puts them on top of its own copy
of the source. The game's folder is never written to, so undoing the changes is deleting that folder.

What an AI writes is not trusted. It may only change or add C and C++ files that are inside the source. Build files and
scripts are out of its reach, because building runs those with the user's access; the few build settings it may ask for
are checked here and written by VitaForge.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import posixpath
import re
import shutil
from pathlib import Path, PurePosixPath

from .limits import DEFAULT_LIMITS
from .port_draft import (ADDED_CODE, DRAFT_DIR, EXTRA_LIBS, HEADER_EXT, SOURCE_EXT, _VITA_PATH, _escape, _in_source, draft_folder,
                         is_draft)
from .projects import _RESERVED_WINDOWS_NAMES, ProjectError, atomic_write_text, is_link

FOLDER = "ai-fixes"
CODE = SOURCE_EXT | HEADER_EXT
# What an AI may be shown besides code: it explains how the game is built elsewhere.
_BUILD_TEXT = re.compile(r"(?i)(?:cmakelists\.txt|(?:gnu)?makefile(?:\.[\w-]+)?|configure\.(?:ac|in)|meson\.build|.+\.(?:cmake|inc|h\.in))")
_SKIPPED = {".git", ".hg", ".svn", ".vitaforge", "node_modules"}
_NEW_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,60}(?<!\.)")
_LIBRARY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,60}")
_DEFINE = re.compile(r"[A-Za-z_]\w{0,60}(?:=[A-Za-z0-9_.+-]{1,60})?")
_GAP = r"(?:\s|/\*(?:[^*]|\*(?!/))*\*/)*"  # what the compiler reads as a space
_INCLUDE = re.compile(rf"(?:#|%:|\?\?=){_GAP}(include|include_next|import|embed|line|(?=\d+{_GAP}\"))\b{_GAP}([^\n]*)")
_JOINING = re.compile(r"##|%:%:|\?\?=\?\?=")
_ASSEMBLY = re.compile(r"\b(?:asm|__asm|__asm__)\b[\s\w]*[({]|\bincbin\b")
MAX_NEW_FILE = 100_000  # characters
MAX_CHANGED_FILES = 40
MAX_SEARCH_BYTES = 64 * 1024 * 1024


class ChangeError(ValueError):
    """Why a change cannot be made, in words for the AI that asked for it."""


def _decode(raw: bytes) -> tuple[str, str]:
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"  # never fails, and gives the same bytes back


def _clash(one: str, other: str) -> bool:
    """Whether two files can't both be there: the same name to Windows, or one is the other's folder."""
    one, other = f"{one}/".lower(), f"{other}/".lower()
    return one.startswith(other) or other.startswith(one)


def _check_new_code(path: str, before: str, after: str, in_game) -> None:
    """Refuse code that would have the compiler read files outside the game, or the game write to a real port's. The
    game's own code is not judged. `in_game` says whether a path is a file of the game.

    Reading C the way a compiler does takes a compiler, so this cannot catch everything. It tells an honest AI what not
    to do. What keeps the user's files safe is that such a build cannot open them (builder/confine.py)."""
    def joined(text: str) -> str:
        return re.sub(r"(?:\\|\?\?/)[ \t\f\v\r\0]*\n", "", text)  # a line can go on after a backslash

    def bare(text: str) -> str:
        return re.sub(r"/\*.*?\*/", " ", joined(text), flags=re.S)

    def named(text: str) -> set[tuple[str, str]]:
        # Looked for everywhere, also in what seems to be a comment or a string: only a compiler knows which it is.
        return {(word, " ".join(rest.split())) for word, rest in _INCLUDE.findall(joined(text))}

    def allowed(word: str, rest: str) -> bool:
        found = re.match(r'<([^>]+)>|"([^"]+)"', rest)
        if not found or word in ("line", ""):  # those make the compiler show another file's lines
            return False
        target = (found.group(1) or found.group(2)).replace("\\", "/")
        if target.startswith(("/", "~")) or ":" in target:
            return False
        # The compiler also looks from VitaSDK's folders, so a path that goes up has to be a file that is there.
        return ".." not in target.split("/") or in_game(posixpath.normpath(posixpath.join(posixpath.dirname(path), target)))

    for word, rest in sorted(named(after) - named(before)):
        if not allowed(word, rest):
            raise ChangeError(f"{path}: an #include must name a file in the game or in VitaSDK, and #line cannot be used: "
                              f"#{word} {rest[:100]}")
    if len(_JOINING.findall(joined(after))) > len(_JOINING.findall(joined(before))):
        raise ChangeError(f"{path}: the ## of macros cannot be added. Write the names out instead.")
    if len(_ASSEMBLY.findall(bare(after))) > len(_ASSEMBLY.findall(bare(before))):
        raise ChangeError(f"{path}: assembly code cannot be added. Write it in C instead.")
    if set(_VITA_PATH.findall(after)) - set(_VITA_PATH.findall(before)):
        raise ChangeError(f"{path}: don't write Vita paths such as ux0: in the code, because they can reach another "
                          "game's files. A file opened by a relative path already goes to the game's own folder.")


class AiChanges:
    """The changes for one source folder of one project."""

    def __init__(self, project_root: Path, source: Path):
        kept = draft_folder(source)
        self.source, self.draft = Path(source), Path(project_root) / kept
        self.folder = Path(project_root) / FOLDER / kept.removeprefix(f"{DRAFT_DIR}/")
        self.files = self.folder / "files"
        self._listed: dict[str, Path] | None = None
        self._load()

    def _load(self) -> None:
        self.was: dict[str, str | None] = {}  # changed file -> the hash of the game's own, or None for a new file
        self.libraries: list[str] = []
        self.left_out: list[str] = []
        self.defines: list[str] = []
        try:
            path = self.folder / "changes.json"
            if path.stat().st_size > DEFAULT_LIMITS.max_manifest_bytes:
                raise ValueError("too large")
            data = json.loads(path.read_text(encoding="utf-8"))
            self.was = {str(name): value for name, value in data["files"].items() if self._is_plain(str(name))}
            self.libraries = [name for name in data["libraries"] if _LIBRARY.fullmatch(name)]
            self.defines = [name for name in data["defines"] if _DEFINE.fullmatch(name)]
            self.left_out = [name for name in data["left_out"] if self._is_plain(name)]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
            raise ProjectError(f"The record of the AI's changes cannot be read. Delete {self.folder} to undo them.") from exc

    @staticmethod
    def _is_plain(name: str) -> bool:
        path = PurePosixPath(name)
        return bool(name) and not re.search(r'[\0-\x1f;\\:]', name) and not path.is_absolute() and ".." not in path.parts

    def __bool__(self) -> bool:
        return bool(self.was or self.libraries or self.left_out or self.defines)

    # ------------------------------------------------------------------ reading

    def listed(self) -> dict[str, Path]:
        """The game's files an AI may be shown, by their path in the source. Links are not followed. The files the
        user put in vita-port win over the game's, as they do in a build."""
        if self._listed is not None:
            return self._listed
        found: dict[str, Path] = {}
        entries = 0
        for root in (self.source, self.draft):
            for directory, folders, files in os.walk(root):
                here = Path(directory)
                folders[:] = sorted(name for name in folders if name not in _SKIPPED and not name.startswith("build-vita")
                                    and not is_link(here / name) and not (root == self.draft and name == ADDED_CODE))
                entries += len(folders) + len(files)
                if entries > DEFAULT_LIMITS.max_source_entries:
                    raise ProjectError("The source folder has too many files for this.")
                for name in files:
                    relative = (here / name).relative_to(root).as_posix()
                    if ((PurePosixPath(name).suffix.lower() in CODE or _BUILD_TEXT.fullmatch(name))
                            and self._is_plain(relative) and not (here / name).is_symlink()):
                        found[relative] = here / name
        self._listed = found
        return found

    def names(self) -> list[str]:
        return sorted({*self.listed(), *self.was}, key=lambda name: (name.count("/"), name.lower()))

    def find(self, asked: str) -> str:
        """The file an AI means, or a ChangeError that helps it find the right one."""
        name = asked.strip().replace("\\", "/").removeprefix("./")
        names = self.names()
        if name in names:
            return name
        same = [other for other in names if other.lower() == name.lower()]
        if len(same) == 1:
            return same[0]
        base = name.rpartition("/")[2].lower()
        close = ([other for other in names if other.rpartition("/")[2].lower() == base]
                 or difflib.get_close_matches(name, names, 3))
        raise ChangeError(f"There is no file {name[:200]} that you can see or change."
                          + (f" Did you mean {' or '.join(close[:3])}?" if close else ""))

    def _raw(self, name: str, original: bool = False) -> bytes:
        path = self.files / name
        if original or name not in self.was or not path.is_file():
            path = self.listed().get(name)
        if path is None:
            return b""
        try:
            if path.is_symlink() or path.stat().st_size > DEFAULT_LIMITS.max_source_file_bytes:
                raise ChangeError(f"{name} is too large to work with.")
            return path.read_bytes()
        except OSError as exc:
            raise ProjectError(f"Could not read {name}: {exc.strerror or exc}") from exc

    def text(self, name: str, original: bool = False) -> str:
        """The file as the next build will see it, or as it is in the game."""
        return _decode(self._raw(name, original))[0].replace("\r\n", "\n")

    def search(self, words: str, most: int) -> list[str]:
        """Lines that hold `words`, as "file:line: text"."""
        found, read = [], 0
        for name in self.names():
            try:
                text = self.text(name)
            except (ChangeError, ProjectError):
                continue
            read += len(text)
            if words in text:
                for number, line in enumerate(text.split("\n"), 1):
                    if words in line:
                        found.append(f"{name}:{number}: {line.strip()[:200]}")
                        if len(found) == most:
                            return [*found, "(there are more)"]
            if read > MAX_SEARCH_BYTES:
                return [*found, "(the search stopped here, because the game is large)"]
        return found

    def moved_on(self) -> list[str]:
        """Files the user has changed since the AI did, which its versions would hide."""
        def now(name: str) -> str | None:
            return hashlib.sha256(self._raw(name, original=True)).hexdigest() if name in self.listed() else None
        return [name for name, was in self.was.items() if now(name) != was]

    @property
    def fits_draft(self) -> bool:
        """Whether the build file is VitaForge's draft, so that its settings can be added to."""
        try:
            return is_draft((self.draft / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace"))
        except OSError:
            return False

    # ------------------------------------------------------------------ changing

    def _new_name(self, asked: str) -> str:
        name = asked.strip().replace("\\", "/").removeprefix("./")
        parts = name.split("/")
        if not all(_NEW_PART.fullmatch(part) and part.split(".")[0].upper() not in _RESERVED_WINDOWS_NAMES
                   for part in parts) or len(parts) > 12:
            raise ChangeError(f"{name[:200]} cannot be the name of a new file. Use a plain path inside the game's folder.")
        if PurePosixPath(name).suffix.lower() not in CODE:
            raise ChangeError(f"{name}: only C and C++ files can be added.")
        if parts[0].lower() == ADDED_CODE or any(part.lower() in _SKIPPED or part.lower().startswith("build-vita")
                                                 for part in parts[:-1]):
            raise ChangeError(f"{name}: that folder is not part of the game.")
        if any(other.lower() == name.lower() for other in self.names()):
            raise ChangeError(f"{name} already exists. Change it with EDIT.")
        if clash := next((other for other in self.was if _clash(name, other)), ""):
            raise ChangeError(f"{name} and {clash} cannot both be there.")
        for root in (self.source, self.draft):
            here = root
            for index, part in enumerate(parts):
                here = here / part
                last = index == len(parts) - 1
                if here.is_symlink() or here.exists() and (last or not here.is_dir()):
                    raise ChangeError(f"{name} cannot be added, because something else is there.")
        return name

    @staticmethod
    def _replace(name: str, text: str, old: str, new: str) -> str:
        old, new = old.strip("\n"), new.strip("\n")
        if not old.strip():
            raise ChangeError(f"{name}: the text to find is empty.")
        if (count := text.count(old)) == 1:
            return text.replace(old, new)
        if count > 1:
            raise ChangeError(f"{name}: the text to find is there {count} times. Include more lines, so that it fits one place.")
        # AIs often lose spaces at the ends of lines, so compare whole lines without those.
        lines, wanted = text.split("\n"), [line.rstrip() for line in old.split("\n")]
        at = [start for start in range(len(lines) - len(wanted) + 1)
              if all(lines[start + index].rstrip() == line for index, line in enumerate(wanted))]
        if len(at) == 1:
            return "\n".join([*lines[:at[0]], *([new] if new else []), *lines[at[0] + len(wanted):]])
        raise ChangeError(f"{name}: the text to find is not in the file. Ask to READ it, then copy the text exactly.")

    def apply(self, edits: list[tuple[str, str, str]], new_files: list[tuple[str, str]] = (), libraries: list[str] = (),
              left_out: list[str] = (), defines: list[str] = ()) -> str:
        """Make all of these changes, or none and say why. Returns them as a diff."""
        before: dict[str, str] = {}
        after: dict[str, str] = {}
        for asked, old, new in edits:
            name = self.find(asked)
            if PurePosixPath(name).suffix.lower() not in CODE:
                raise ChangeError(f"{name} cannot be changed, only read. You can change C and C++ files"
                                  + (", and ask for LIBRARY, LEAVE OUT and DEFINE." if self.fits_draft else "."))
            before.setdefault(name, self.text(name))
            after[name] = self._replace(name, after.get(name, before[name]), old, new)
        for asked, text in new_files:
            again = asked.strip() in self.was and self.was[asked.strip()] is None  # its own file, written afresh
            name = asked.strip() if again else self._new_name(asked)
            if len(text) > MAX_NEW_FILE:
                raise ChangeError(f"{name} is too long.")
            if clash := next((other for other in after if other != name and _clash(name, other)), ""):
                raise ChangeError(f"{name} and {clash} cannot both be there.")
            before[name], after[name] = self.text(name), text.strip("\n") + "\n"
        after = {name: text for name, text in after.items() if text != before[name] or name not in self.names()}

        def in_game(path: str) -> bool:
            return not path.startswith("../") and (path in after or any(
                (root / path).is_file() for root in (self.source, self.draft, self.files)))
        for name, text in after.items():
            _check_new_code(name, before[name], text, in_game)
        libraries = [name.removeprefix("-l") for name in libraries]
        for names, rule, what in ((libraries, _LIBRARY, "library name"), (defines, _DEFINE, "setting")):
            for name in names:
                if not rule.fullmatch(name):
                    raise ChangeError(f"{name[:100]} is not a {what} that can be used here.")
        left_out = [self.find(name) for name in left_out]
        if (libraries or left_out or defines) and not self.fits_draft:
            raise ChangeError("This game has a build file of its own, so LIBRARY, LEAVE OUT and DEFINE cannot be used.")
        settings = [(kept, [name for name in dict.fromkeys(asked) if name not in kept]) for kept, asked in (
            (self.libraries, libraries), (self.left_out, left_out), (self.defines, defines))]
        if not after and not any(new for _, new in settings):
            raise ChangeError("That changes nothing: the build already has it.")
        if len({*self.was, *after}) > MAX_CHANGED_FILES:
            raise ChangeError("That is more files than can be changed.")

        encoded = {}
        for name, text in after.items():
            raw = self._raw(name)
            encoding = _decode(raw)[1]
            try:
                text.encode(encoding)
            except UnicodeEncodeError:
                raise ChangeError(f"{name}: use plain English letters and signs only in this file.") from None
            windows = raw.count(b"\r\n") * 2 > raw.count(b"\n")
            encoded[name] = (text.replace("\n", "\r\n") if windows else text, encoding)
        was = {name: self.was[name] if name in self.was else
               hashlib.sha256(self._raw(name, original=True)).hexdigest() if name in self.listed() else None for name in after}
        old = {name: (self.files / name).read_bytes() if (self.files / name).is_file() else None for name in encoded}
        record = self.was, self.libraries, self.left_out, self.defines
        self.was = {**self.was, **was}
        self.libraries, self.left_out, self.defines = ([*kept, *new] for kept, new in settings)
        written = []
        try:
            self._save()  # first, so that no changed file is ever there without being shown
            for name, (text, encoding) in encoded.items():
                atomic_write_text(self.files / name, text, encoding)
                written.append(name)
        except BaseException:
            for name in written:
                if old[name] is None:
                    (self.files / name).unlink()
                else:
                    atomic_write_text(self.files / name, old[name].decode("latin-1"), "latin-1")  # the same bytes
            self.was, self.libraries, self.left_out, self.defines = record
            self._save()  # last, for the same reason
            raise
        return "\n".join([*(self._diff(name, before[name], after[name]) for name in after),
                          *self._settings_in_words(*(new for _, new in settings))])

    def _save(self) -> None:
        atomic_write_text(self.folder / "changes.json", json.dumps({
            "schema": 1, "files": self.was, "libraries": self.libraries, "left_out": self.left_out,
            "defines": self.defines}, indent=2, ensure_ascii=False) + "\n")

    def undo(self) -> None:
        """Forget every change. The game's own files never had them."""
        if self.files.exists():
            shutil.rmtree(self.files)
        (self.folder / "changes.json").unlink(missing_ok=True)  # last, so that a failure half-way still shows
        self._load()

    # ------------------------------------------------------------------ showing and building

    @staticmethod
    def _diff(name: str, before: str, after: str) -> str:
        lines = difflib.unified_diff(before.split("\n") if before else [], after.rstrip("\n").split("\n") if not before else
                                     after.split("\n"), lineterm="", n=2)
        return "\n".join([f"{'Changed' if before else 'New file'}: {name}", *list(lines)[2:], ""])

    @staticmethod
    def _settings_in_words(libraries: list[str], left_out: list[str], defines: list[str]) -> list[str]:
        return [*(f"Build setting: use the library {name}" for name in libraries),
                *(f"Build setting: leave out {name}" for name in left_out),
                *(f"Build setting: define {name}" for name in defines)]

    def diff(self) -> str:
        """Every change so far, against the game's own files."""
        return "\n".join([*(self._diff(name, self.text(name, original=True), self.text(name)) for name in self.was),
                          *self._settings_in_words(self.libraries, self.left_out, self.defines)])

    def in_words(self) -> str:
        files, settings = len(self.was), len(self.libraries) + len(self.left_out) + len(self.defines)
        parts = ([f"{files} file{'' if files == 1 else 's'}"] if files else []) + (
            [f"{settings} build setting{'' if settings == 1 else 's'}"] if settings else [])
        return " and ".join(parts)

    def build_additions(self) -> str:
        """CMake to add to the end of a drafted build file. Every name in it has been checked, and is quoted."""
        if not self or not self.fits_draft:
            return ""
        new = [name for name, was in self.was.items() if was is None]
        sources = [name for name in new if PurePosixPath(name).suffix.lower() in SOURCE_EXT]
        lines = ["", "# Added by VitaForge for this build: changes the user's AI asked for."]
        lines += [f"target_sources(game PRIVATE {_in_source(name)})" for name in sources]
        lines += [f"target_include_directories(game PRIVATE {_in_source(folder)})" for folder in sorted(
            {PurePosixPath(name).parent.as_posix() for name in new if name not in sources})]
        lines += [f'target_compile_definitions(game PRIVATE "{name}")' for name in self.defines]
        if self.left_out:
            lines += ["get_target_property(vf_sources game SOURCES)",
                      *(f'list(REMOVE_ITEM vf_sources "{_escape(name)}" {_in_source(name)})' for name in self.left_out),
                      'set_property(TARGET game PROPERTY SOURCES "${vf_sources}")']
        if self.libraries:  # with what each needs itself, if VitaSDK knows; the others again after them, for the same reason
            extra = [name for library in self.libraries for name in EXTRA_LIBS.get(library.lower(), [])]
            lines += ["find_program(PKG_CONFIG pkg-config REQUIRED)",
                      'set(ENV{PKG_CONFIG_LIBDIR} "$ENV{VITASDK}/arm-vita-eabi/lib/pkgconfig")',
                      'set(ENV{PKG_CONFIG_PATH} "")',
                      "set(vf_added)",
                      f"foreach(name IN ITEMS {' '.join(self.libraries)})",
                      '  execute_process(COMMAND "${PKG_CONFIG}" --static --libs-only-l "${name}" OUTPUT_VARIABLE found',
                      "    RESULT_VARIABLE failed OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)",
                      "  if(failed)",
                      '    set(found "-l${name}")',
                      "  endif()",
                      '  separate_arguments(found UNIX_COMMAND "${found}")',
                      "  list(APPEND vf_added ${found})",
                      "endforeach()",
                      f"foreach(name IN ITEMS {' '.join(dict.fromkeys(extra))})",
                      '  if(EXISTS "$ENV{VITASDK}/arm-vita-eabi/lib/lib${name}.a")',
                      "    list(APPEND vf_added -l${name})",
                      "  endif()",
                      "endforeach()",
                      "get_target_property(vf_libraries game LINK_LIBRARIES)",
                      'target_link_libraries(game PRIVATE "-Wl,--start-group" ${vf_added} "-Wl,--end-group" ${vf_libraries})']
        return "\n".join(lines) + "\n"
