"""Headers a game asks for by a name that does not work when it is built for the Vita.

Windows and macOS treat sdl.h and SDL.h as one file; the Vita's compiler runs on Linux, which does not. A draft
answers such a name with a small file that includes the real one, so the game's code stays as it is. The same
way, a game whose download leaves out a library that VitaForge carries (libraries/) is given that copy.
"""
from __future__ import annotations

import os
import posixpath
import re
from pathlib import Path

LIBRARIES = Path(__file__).resolve().parent.parent / "libraries"
# header -> the library's folder here, and the files a build needs from it
CARRIED = {
    name: ("tinyxml", ("tinystr.cpp", "tinystr.h", "tinyxml.cpp", "tinyxml.h", "tinyxmlerror.cpp", "tinyxmlparser.cpp"))
    for name in ("tinyxml.h", "tinystr.h")
}
CARRIED_NAMES = {"tinyxml": "TinyXML 2.6.2"}
_CLEAN = re.compile(r"[A-Za-z0-9_+-][A-Za-z0-9_+.-]*(/[A-Za-z0-9_+-][A-Za-z0-9_+.-]*)*")
_UNSAFE = re.compile(r'["\\$;\x00-\x1f\x7f]')  # would end or change the CMake or C line a real path is written into
_INCLUDE = re.compile(r'(?m)^[ \t]*#[ \t]*include[ \t]*([<"])([^>"\n]+)[>"]')


SOURCE_EXT = (".c", ".cc", ".cpp", ".cxx")
# Standard C++ headers that older compilers' own headers brought in, so that many games never ask for them.
_STANDARD = {
    "algorithm": re.compile(r"\bstd::(sort|stable_sort|min|max|clamp|find|find_if|swap|reverse|copy|fill|transform|count|count_if|"
                            r"remove|remove_if|unique|random_shuffle|shuffle|lower_bound|upper_bound|for_each)\b"),
    "cstdint": re.compile(r"\bu?int(8|16|32|64)_t\b|\bu?intptr_t\b"),
    "cstring": re.compile(r"\b(mem(cpy|set|move|cmp)|str(len|cpy|ncpy|cat|ncat|cmp|ncmp|chr|rchr|str|dup))\s*\("),
    "cstdlib": re.compile(r"\b(malloc|calloc|realloc|free|atoi|atof|strtol|getenv|exit|abs|rand|srand|qsort)\s*\("),
    "cstdio": re.compile(r"\b(f?printf|sn?printf|fopen|fread|fwrite|fclose|FILE)\b"),
    "memory": re.compile(r"\bstd::(unique_ptr|shared_ptr|weak_ptr|make_shared|make_unique)\b"),
    "functional": re.compile(r"\bstd::(function|bind|less|greater)\b"),
    "limits": re.compile(r"\bstd::numeric_limits\b"),
}
_CHECKED = re.compile(r"\bHAVE_[A-Z0-9_]+\b")


def standard_headers(code: str) -> list[str]:
    """The standard headers a C++ file uses but does not ask for by name."""
    asked = {name.strip().removesuffix(".h") for _, name in _INCLUDE.findall(code)}
    return [name for name, uses in _STANDARD.items() if uses.search(code) and not asked & {name, name.removeprefix("c")}]


def config_h(code: str, sdk: Path | None, package: dict[str, str], libraries: list[str]) -> list[str]:
    """CMake lines that write the config.h which a game's configure script would, from what the code asks about.

    Headers are looked up in the SDK now; functions are looked up in its C library when the build is set up."""
    present = {re.sub(r"[^A-Z0-9]", "_", f"HAVE_{name}".upper()) for name, _ in sdk_headers(sdk)}
    present |= {f"HAVE_{start}{library}".upper() for library in libraries for start in ("", "LIB")}
    asked = sorted(set(_CHECKED.findall(code)) - {"HAVE_CONFIG_H"})
    text = "/* Written by VitaForge in place of the game's configure script. */\n"
    for key, value in sorted(package.items()):
        text += f'#ifndef {key}\n#define {key} "{value}"\n#endif\n'
    text += "".join(f"#define {name} 1\n" for name in ("STDC_HEADERS", *(name for name in asked if name in present)))
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")
    lines = [f'set(config "{escaped}")']
    functions = [name for name in asked if name not in present and not name.endswith("_H")]
    if functions:
        lines += [
            'execute_process(COMMAND "${CMAKE_NM}" -g "$ENV{VITASDK}/arm-vita-eabi/lib/libc.a"',
            '  "$ENV{VITASDK}/arm-vita-eabi/lib/libm.a" OUTPUT_VARIABLE symbols ERROR_QUIET)',
            "foreach(check " + " ".join(functions) + ")",
            '  string(REGEX REPLACE "^HAVE_(DECL_)?" "" function "${check}")',
            '  string(TOLOWER "${function}" function)',
            '  if(symbols MATCHES " [TWV] ${function}\n")',
            '    string(APPEND config "#define ${check} 1\\n")',
            "  endif()",
            "endforeach()",
        ]
    return [*lines, 'file(WRITE "${VFD_HEADERS}/config.h" "${config}")']


def sdk_headers(sdk: Path | None) -> list[tuple[str, str]]:
    """(name a game can include, path inside the SDK) for every header of the SDK, in the order they are searched."""
    if sdk is None:
        return []
    include = sdk / "arm-vita-eabi" / "include"
    roots = [include / "SDL2", include, *sorted((include / "c++").glob("*")),
             *sorted((sdk / "lib" / "gcc" / "arm-vita-eabi").glob("*/include"))]
    found = []
    for root in roots:
        for directory, folders, files in os.walk(root):
            folders.sort()
            here = Path(directory)
            found += [((here / name).relative_to(root).as_posix(), (here / name).relative_to(sdk).as_posix())
                      for name in sorted(files)]
    return found


class Headers:
    """What the game's includes lead to, given the headers in its source and in VitaSDK."""

    def __init__(self, headers: list[str], include_dirs: list[str], sdk: Path | None):
        self.exact = set(headers)
        self.include_dirs = include_dirs
        self.any_case: dict[str, set[str]] = {}
        for path in headers:
            self.any_case.setdefault(path.lower(), set()).add(path)
        self.names = {posixpath.basename(path).lower() for path in headers}
        self.sdk_exact: set[str] = set()
        self.sdk_any_case: dict[str, str] = {}
        for name, path in sdk_headers(sdk):
            self.sdk_exact.add(name)
            self.sdk_any_case.setdefault(name.lower(), path)
        self.forwards: dict[str, str] = {}  # name the game uses -> CMake path of the real file
        self.other_case: dict[str, str] = {}  # the same, only those that differ in capitals, as shown to the user
        self.unclear: set[str] = set()
        self.carried: set[str] = set()
        self.wants_config = False  # asks for a config.h that is not there
        self.sources: dict[str, str] = {}  # each source file, in lower case, and its real name
        self.included_sources: set[str] = set()

    def add_sources(self, sources: list[str]) -> None:
        """Files that would be compiled, to find those that another file includes instead."""
        self.sources = {path.lower(): path for path in sources}

    def add_file(self, path: str, code: str) -> None:
        for mark, name in _INCLUDE.findall(code):
            self._add(posixpath.dirname(path), name.strip(), mark == '"')

    def _add(self, folder: str, name: str, quoted: bool) -> None:
        if not _CLEAN.fullmatch(name):
            return
        places = [posixpath.normpath(posixpath.join(where, name))
                  for where in ([folder] if quoted else []) + self.include_dirs]
        if name.lower().endswith(SOURCE_EXT):
            for place in places:
                real = self.sources.get(place.lower())
                if real:
                    self.included_sources.add(real)
                    if real != place and not _UNSAFE.search(real):
                        self._forward(name, "${CMAKE_SOURCE_DIR}/" + real, real)
                    break
            return
        if name in self.sdk_exact or any(place in self.exact for place in places):
            return
        for place in places:
            matches = self.any_case.get(place.lower())
            if matches:
                if len(matches) > 1:
                    self.unclear.add(name)
                else:
                    match = next(iter(matches))
                    if not _UNSAFE.search(match):
                        self._forward(name, "${CMAKE_SOURCE_DIR}/" + match, match)
                return
        if name == "config.h":
            self.wants_config = True
            return
        real = self.sdk_any_case.get(name.lower())
        if real:
            self._forward(name, "$ENV{VITASDK}/" + real, posixpath.basename(real))
            return
        base = posixpath.basename(name).lower()
        if base in CARRIED and base not in self.names:
            library = CARRIED[base][0]
            self.carried.add(library)
            self.forwards[name] = f"${{CMAKE_SOURCE_DIR}}/{{added}}/libraries/{library}/{base}"

    def _forward(self, name: str, path: str, shown: str) -> None:
        if self.forwards.setdefault(name, path) != path:  # two folders each have their own: neither is right for both
            self.unclear.add(name)
        self.other_case[name] = shown

    def result(self) -> dict[str, str]:
        return {name: path for name, path in sorted(self.forwards.items()) if name not in self.unclear}


def library_files(library: str) -> dict[str, str]:
    names = next(files for folder, files in CARRIED.values() if folder == library)
    return {f"libraries/{library}/{name}": (LIBRARIES / library / name).read_text(encoding="utf-8") for name in names}
