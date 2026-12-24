"""Write a first-draft Vita build for source that has none. Reads the source; runs nothing.

The draft is a starting point for a port, not a port: it does not change the game's code. It is kept
in the VitaForge project (vita-port/<source>/), one folder per source, so the game's own folder is never
written to. Also finds a Vita build the source already has, so it is used instead of a draft.
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent.parent / "vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

from vita_porter import init as porter_init  # noqa: E402
from vita_porter import scan  # noqa: E402

from .limits import DEFAULT_LIMITS, Limits  # noqa: E402
from .projects import ProjectError  # noqa: E402

DRAFT_DIR = "vita-port"
# Code a draft adds: saves and memory always, screen and buttons where they apply. RUNTIME holds it;
# ADDED_CODE is where it goes.
RUNTIME = Path(__file__).resolve().parent.parent / "port_runtime"
ADDED_CODE = "vitaforge-draft"
# The one added file that is the person's: the others are replaced whenever a draft is written again.
ADDED_SETTINGS = f"{ADDED_CODE}/settings.txt"
# Memory for a drafted game, in MB. newlib gives 128 without being asked, which a PC game can outgrow; a Vita app
# has about 256 MB for its program, stacks, libraries and this together, so 192 leaves about 64 for the rest.
MEMORY_MB, MEMORY_LOW_MB, MEMORY_HIGH_MB = 192, 16, 224
ADDED_DATA = "add-data"  # in the source's draft folder: files the source does not include
SOURCE_EXT = {".c", ".cc", ".cpp", ".cxx"}
HEADER_EXT = {".h", ".hh", ".hpp", ".hxx", ".inl", ".ipp"}
# Folders that usually hold other platforms, tests or documentation rather than the game.
NOT_GAME = {"test", "tests", "example", "examples", "demo", "demos", "doc", "docs", "android", "ios",
            "win32", "windows", "msvc", "visualc", "macosx", "macos", "linux", "emscripten", "xcode", ADDED_DATA,
            ADDED_CODE}
NOT_DATA = NOT_GAME | {"po", "m4", "cmake", "autom4te.cache", "debian", "packaging", "installer", "dist"}
BUILD_FILES = re.compile(r"(?i)^(makefile(\..*)?|cmakelists\.txt|.*\.(am|in|mk|cmake|vcxproj|sln)|\..*)$")
# pkg-config module for each library the scanner can report.
PKG_MODULES = {"sdl2": "sdl2", "sdl2_image": "SDL2_image", "sdl2_mixer": "SDL2_mixer", "sdl2_ttf": "SDL2_ttf",
               "sdl2_net": "SDL2_net", "sdl2_gfx": "SDL2_gfx", "zlib": "zlib", "libpng": "libpng",
               "freetype": "freetype2", "vorbis": "vorbisfile", "ogg": "ogg", "expat": "expat"}
# Static libraries that the SDL add-ons need but their pkg-config files leave out.
EXTRA_LIBS = {"sdl2_image": ["jpeg", "png16", "webp", "sharpyuv", "z"], "sdl2_mixer": ["FLAC", "vorbisfile",
              "vorbis", "ogg", "modplug", "mpg123"], "sdl2_ttf": ["freetype", "bz2", "png16", "z"]}
_MAIN = re.compile(r"(?m)^[ \t]*(?:(?:extern\s+\"C\"\s+)?(?:int|void)\s+)?(?:SDL_)?main\s*\(")
_OTHER_PLATFORM = re.compile(r"_*(WIN32|WIN64|WINDOWS|MINGW\w*|APPLE|DARWIN|LINUX|ANDROID|MACOSX?|UNIX|HAIKU)_*")
_DEFINE = re.compile(r"-D([A-Za-z_]\w*)(=(?:\\?\"[^\"\n]*?\\?\"|'[^'\n]*'|[^\s'\"\\]+))?")


# What a setting is for, judged by its name and that of the variable it comes from. Only settings that are
# written to are pointed at the draft's own folder.
_WRITTEN = re.compile(r"CONF|CFG|SAVE|SCORE|HISC|(?<![A-Z])HS|USER|APPDATA|PREF(?!IX)|SETTING|PROFILE|SLOT|"
                      r"(?<![A-Z])LOG(?!O)|CACHE|WRIT|HOME|STATE")
_READ = re.compile(r"DATA|SHARE|ASSET|PIC|IMAGE|IMG|GFX|GRAPHIC|SOUND|SND|SFX|MUSIC|THEME|LEVEL|FONT|LOCALE|LANG|"
                   r"DOC|SRC|SOURCE|MAP|SPRITE|TEXTURE|SHADER|RESOURCE|(?<![A-Z])RES(?![A-Z])|INSTALL|PREFIX|"
                   r"MEDIA|VIDEO|MODEL|ICON|LOGO|LIB")
_SAVE_FILE = re.compile(r"(?i)\.(sav|save|cfg|conf|ini|hscr)$")
# A path on one of the Vita's drives, any of which can hold another port's files.
_VITA_PATH = re.compile(r"""(?i)\b(?:ux0|ur0|uma0|imc0|xmc0):[^\s"';\\)]*""")
_DRAFT_FOLDER = re.compile(r"ux0:data/[^/]+-draft-[0-9a-f]{8}(?=/|$)")


def _in_own_folder(path: str, data_folder: str) -> str:
    """Where a draft points a Vita path: the same place, below the draft's own folder."""
    own = f"ux0:data/{data_folder}"
    if path == own or path.startswith(own + "/"):
        return path
    rest = path.split(":", 1)[1].lstrip("/")
    top, _, after = rest.partition("/")
    if top.lower() != "data":
        return f"{own}/{rest}"
    name, slash, below = after.partition("/")
    if not name:
        return f"{own}/"
    if "%" in name or (not slash and re.fullmatch(r"[^.].*\.\w{1,5}", name)):  # a pattern or a file, not a folder
        return f"{own}/{after}"
    return own + slash + below


def shared_paths(build_file: str) -> list[str]:
    """Vita paths a build file names that are not in a draft's own folder, comments aside."""
    lines = "\n".join(line for line in build_file.splitlines() if not line.lstrip().startswith("#"))
    return sorted({path for path in _VITA_PATH.findall(lines) if not _DRAFT_FOLDER.match(path)})


def _use(key: str, variable: str, text: str) -> str | None:
    """"written", "read", or None when it cannot be told."""
    names = (key.upper(), variable.upper())
    if any(map(_WRITTEN.search, names)) or _SAVE_FILE.search(text):
        return "written"
    return "read" if any(map(_READ.search, names)) else None


# What the game's code does with the screen, keys and controllers, to choose what a draft adds.
_DRAWS = re.compile(r"\bSDL_Create(Renderer|WindowAndRenderer)\b")
_READS_KEYS = re.compile(r"\bSDL_(KEYDOWN|KEYUP|GetKeyboardState)\b")
_USES_CONTROLLER = re.compile(r"\bSDL_GameControllerOpen\b")
_USES_JOYSTICK = re.compile(r"\bSDL_JoystickOpen\b")
_SETTINGS = """# VitaForge draft settings. Change what follows an "=", then run Build package again.
# Lines starting with # are notes.

# memory = how many MB the game may use for itself, from {low} to {high}. Lower it if the game will not
# start; raise it if the game runs out. A game whose code sets its own amount ignores this.
memory = {memory}
"""
_SCREEN_SETTINGS = """
# screen = fit    the game's picture fills the Vita screen without stretching
# screen = off    leave the screen to the game
screen = {screen}

# controls = keys    the buttons and left stick below type these keys
# controls = off     leave the controls to the game
controls = {controls}

# Key names are SDL's, for example: A, 5, Space, Return, Escape, Tab, Backspace, Up,
# Left Ctrl, Left Alt, Left Shift, F1. Use none for a button that should do nothing.
up = Up
down = Down
left = Left
right = Right
stick up = Up
stick down = Down
stick left = Left
stick right = Right
cross = Space
circle = Escape
square = Left Ctrl
triangle = Left Alt
l = Left Shift
r = Tab
start = Return
select = P
"""


def settings_text(screen: bool | None = None, controls: bool = False) -> str:
    """The settings file: memory, and the screen and button lines when the draft adds those (screen not None)."""
    text = _SETTINGS.format(low=MEMORY_LOW_MB, high=MEMORY_HIGH_MB, memory=MEMORY_MB)
    if screen is None:
        return text
    return text + _SCREEN_SETTINGS.format(screen="fit" if screen else "off", controls="keys" if controls else "off")


# The file calls vitaforge_files.c takes over, by linking with -Wl,--wrap.
_WRAPPED = ("fopen", "freopen", "open", "stat", "lstat", "access", "truncate", "mkdir", "rmdir", "remove", "unlink",
            "rename", "chdir", "getcwd", "opendir", "readdir", "readdir_r", "closedir", "rewinddir", "seekdir",
            "telldir", "dirfd")
_OWN_MEMORY = re.compile(r"\b_newlib_heap_size_user\b")


def wrap_options(sdl: bool) -> list[str]:
    return [f"-Wl,--wrap={name}" for name in _WRAPPED + (("SDL_GetPrefPath",) if sdl else ())]


def _runtime(*names: str) -> dict[str, str]:
    return {f"{ADDED_CODE}/{name}": (RUNTIME / name).read_text(encoding="utf-8") for name in names}


def _file_notes(code: str, folder: str, own: str, sdl: bool) -> list[str]:
    """Notes about where a draft saves and how much memory it has."""
    preferences = f" SDL's preference folder is in {own} too." if sdl else ""
    saves = (f"Saves and settings: a file the game writes next to itself (a relative path or app0:) goes to "
             f"{own}/saved, and is read from there before the packaged one.{preferences} VitaForge's messages go to "
             f"{own}/vitaforge-log.txt. Full paths such as ux0: in the game's code, and the Vita's own sce file "
             "calls, are not redirected.")
    where = f"{folder}/{ADDED_CODE}/settings.txt"
    if _OWN_MEMORY.search(code):
        memory = (f"Memory: the game's code sets its own amount (_newlib_heap_size_user), so that is used and "
                  f"memory = in {where} has no effect.")
    else:
        memory = (f"Memory: the game may use {MEMORY_MB} MB (the usual default is 128 MB, and a Vita app has "
                  f"about 256 MB for everything). To change it: memory = in {where}, then build again. Not checked "
                  "on a real Vita.")
    return [saves, memory]


def _added_code(code: str, folder: str) -> tuple[dict[str, str], list[str]]:
    """The files a draft adds for the screen and buttons (none if neither applies), and notes about them."""
    draws, reads_keys = bool(_DRAWS.search(code)), bool(_READS_KEYS.search(code))
    if not draws and not reads_keys:
        return {}, []
    own_controller = bool(_USES_CONTROLLER.search(code))
    controls = reads_keys and not own_controller
    where = f"{folder}/{ADDED_CODE}/settings.txt"
    if draws:
        screen_note = ("Screen: a window smaller or larger than the Vita's 960x544 is scaled to fit it without "
                       f"stretching. A game that already fills the screen is left alone, and one that asks for true "
                       f"fullscreen (SDL_WINDOW_FULLSCREEN) at another size is not scaled. To turn this off: "
                       f"screen = off in {where}.")
    else:
        screen_note = "Screen: not changed. The game does not draw with SDL's renderer."
    if own_controller:
        buttons = ("Buttons: the game has its own controller support, so it is left alone. To have the buttons "
                   f"type keys instead: controls = keys in {where}.")
    elif not reads_keys:
        buttons = ("Buttons: not changed. The game does not appear to read the keyboard. To have the buttons type "
                   f"keys anyway: controls = keys in {where}.")
    else:
        buttons = ("Buttons: the D-pad and left stick type the arrow keys, Cross Space, Circle Escape, Start "
                   f"Return. See and change them all in {where}.")
        if _USES_JOYSTICK.search(code):
            buttons += (" The game's own joystick code expects a PC controller, so it is switched off; "
                        "controls = off brings it back.")
    files = _runtime("vitaforge_draft.c", "vitaforge_draft.h")
    files[ADDED_SETTINGS] = settings_text(draws, controls)
    return files, [screen_note, buttons]


def draft_folder(source: str | Path) -> str:
    """Where this source's draft lives, relative to the project: one folder for each source path."""
    resolved = Path(source).resolve()
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", resolved.name).strip("-.")[:40] or "source"
    key = hashlib.sha256(os.path.normcase(str(resolved)).encode("utf-8", "surrogatepass")).hexdigest()[:12]
    return f"{DRAFT_DIR}/{slug}-{key}"


def draft_identity(*paths: str | Path) -> str:
    """What makes one draft different from another: the project that holds it and the source it is for."""
    text = "\0".join(os.path.normcase(str(Path(path).resolve())) for path in paths)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def draft_ids(name: str, identity: str) -> tuple[str, str]:
    """A title ID and ux0:data folder of the draft's own, so that it cannot replace a port made from the same
    name or write into that port's folder. VFD marks a draft."""
    number = int(identity[:12], 16)
    title_id = f"VFD{chr(ord('A') + number % 26)}{number // 26 % 100000:05d}"
    return title_id, f"{porter_init.data_folder_name(name)[:24]}-draft-{identity[:8]}"


# A call, not a definition (function(vita_create_vpk ...)) or a comment: CMake commands start their line.
_VITA_CALL = re.compile(r"(?im)^[ \t]*(?:vita_create_vpk|vitaport_package)[ \t]*\(")
_STANDALONE = re.compile(r"(?im)^[ \t]*(?:project|cmake_minimum_required)[ \t]*\(")
_SUBDIRECTORY = re.compile(r"(?im)^[ \t]*add_subdirectory[ \t]*\([ \t]*\"?([^\s\")]+)")
_MAKEFILE = re.compile(r"(?i)^((gnu)?makefile(\..*)?|.*\.mk)$")
# Folders whose Vita builds belong to someone else's code, or to samples of it.
VENDORED = {"third_party", "thirdparty", "3rdparty", "external", "externals", "extern", "vendor", "vendored",
            "deps", "submodules", "sample", "samples"}


def _includes(text: str, module: str) -> bool:
    return bool(re.search(rf"(?im)^[ \t]*include[ \t]*\([^)\n]*?(?<![\w-]){re.escape(module)}(?:\.cmake)?[\"\s)]", text))


def _added_by(root_text: str, folder: str) -> bool:
    """True when the top CMakeLists.txt adds this folder, or a folder above it."""
    parts = folder.split("/")
    above = {"/".join(parts[:end]) for end in range(1, len(parts) + 1)}
    for argument in _SUBDIRECTORY.findall(root_text):
        argument = re.sub(r"^\$\{CMAKE_(CURRENT_)?(SOURCE|LIST)_DIR\}/", "", argument)
        if argument.removeprefix("./").rstrip("/") in above:
            return True
    return False


def find_vita_builds(source: str | Path, limits: Limits | None = None) -> tuple[list[str], list[str]]:
    """Return (folders, makefiles) for the Vita builds a source already has.

    folders: where to run a build the workbench can run ("." is the top); more than one means it cannot
    tell which is the game's. makefiles: Vita Makefiles, which it cannot run.
    """
    limits = limits or DEFAULT_LIMITS
    source = Path(source)
    if (source / "vita.toml").is_file():
        return ["."], []

    def read(path: Path) -> str:
        try:
            if path.is_symlink() or path.stat().st_size > limits.max_source_file_bytes:
                return ""
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    top = read(source / "CMakeLists.txt")
    if _VITA_CALL.search(top):
        return ["."], []

    lists: dict[str, str] = {}  # folder -> its CMakeLists.txt
    modules: list[tuple[str, str]] = []  # (module name, text) of .cmake files that make a package
    porter: set[str] = set()
    makefiles: list[str] = []
    entries = 0
    for directory, folders, files in os.walk(source):
        entries += len(folders) + len(files)
        if entries > limits.max_source_entries:
            raise ProjectError("The source folder has too many entries to search for a Vita build.")
        here = Path(directory)
        folders[:] = sorted(
            name for name in folders
            if name.lower() not in NOT_GAME | VENDORED and not name.lower().startswith("build-vita")
            and name not in {".git", ".hg", ".svn", ".vitaforge", "node_modules", "build-sim"}
            and not (here / name / "CMakeCache.txt").is_file())  # a CMake build folder
        folder = here.relative_to(source).as_posix()
        for name in files:
            if name == "CMakeLists.txt":
                lists[folder] = read(here / name)
            elif name == "vita.toml":
                porter.add(folder)
            elif name.lower().endswith(".cmake"):
                text = read(here / name)
                if _VITA_CALL.search(text):
                    modules.append((name[:-len(".cmake")], text))
            elif _MAKEFILE.match(name) and re.search(r"vita-(pack-vpk|mksfoex)", read(here / name)):
                makefiles.append((here / name).relative_to(source).as_posix())

    making = {folder for folder, text in lists.items()
              if _VITA_CALL.search(text) or any(_includes(text, module) for module, _ in modules)}
    found = set(porter)
    for folder in making:
        if folder == "." or _added_by(top, folder):
            found.add(".")
        elif any(folder == own or folder.startswith(own + "/") for own in porter):
            continue
        else:  # its own project, or else pulled in by the top one in a way not recognised here
            found.add(folder if _STANDALONE.search(lists[folder]) or "." not in lists else ".")
    if "." in found:
        return ["."], []
    return sorted(found), [] if found else sorted(makefiles)


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")


def _quote(text: str) -> str:
    """A CMake quoted argument."""
    return f'"{_escape(text)}"'


def _in_source(relative: str) -> str:
    """A quoted path under the source folder. Folder names come from the source, so they are escaped."""
    return '"${CMAKE_SOURCE_DIR}' + ("" if relative == "." else "/" + _escape(relative)) + '"'


def _files_cmake(own: str, sdl: bool) -> list[str]:
    """CMake for saves and memory: the added object files, and the file calls routed to them."""
    wraps = wrap_options(sdl)
    return [
        "# Saves, settings and memory. A file the game writes next to itself goes to its own folder on the Vita:",
        "# the file calls of the game, SDL and the C++ library are routed there when the program is linked.",
        f"set(VFD_HEAP_MB {MEMORY_MB})  # memory = in vitaforge-draft/settings.txt changes this",
        f'set(VFD_SETTINGS "${{CMAKE_SOURCE_DIR}}/{ADDED_SETTINGS}")',
        'if(EXISTS "${VFD_SETTINGS}")',
        '  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${VFD_SETTINGS}")',
        '  file(STRINGS "${VFD_SETTINGS}" vfd_lines)',
        "  foreach(line IN LISTS vfd_lines)",
        '    if(line MATCHES "^[^A-Za-z#]*[Mm][Ee][Mm][Oo][Rr][Yy][ \\t]*=([^#]*)")',
        '      string(STRIP "${CMAKE_MATCH_1}" VFD_HEAP_MB)',
        "    endif()",
        "  endforeach()",
        "endif()",
        f'if(NOT VFD_HEAP_MB MATCHES "^[0-9]+$" OR VFD_HEAP_MB LESS {MEMORY_LOW_MB} '
        f'OR VFD_HEAP_MB GREATER {MEMORY_HIGH_MB})',
        f'  message(FATAL_ERROR "memory in {ADDED_SETTINGS} must be a whole number of MB from {MEMORY_LOW_MB} '
        f"""to {MEMORY_HIGH_MB}, not '${{VFD_HEAP_MB}}'.")""",
        "endif()",
        "add_library(vitaforge_files OBJECT",
        f'  "${{CMAKE_SOURCE_DIR}}/{ADDED_CODE}/vitaforge_files.c"',
        f'  "${{CMAKE_SOURCE_DIR}}/{ADDED_CODE}/vitaforge_heap.c")',
        "target_compile_options(vitaforge_files PRIVATE -std=gnu11)",
        "target_compile_definitions(vitaforge_files PRIVATE",
        f"  _GNU_SOURCE {_quote(f'VFD_OWN_ROOT=\"{own}\"')} VFD_HEAP_MB=${{VFD_HEAP_MB}}{' VFD_SDL' if sdl else ''})",
        *(['target_include_directories(vitaforge_files PRIVATE "$ENV{VITASDK}/arm-vita-eabi/include/SDL2")']
          if sdl else []),
        "target_sources(game PRIVATE $<TARGET_OBJECTS:vitaforge_files>)",
        "target_link_options(game PRIVATE",
        *["  " + " ".join(f'"{option}"' for option in wraps[start:start + 4]) for start in range(0, len(wraps), 4)],
        ")",
    ]


def draft(source: str | Path, limits: Limits | None = None, name: str | None = None,
          folder: str = DRAFT_DIR, identity: str | None = None) -> dict:
    """Return {"cmake": text, "files": {path: text}, "title_id": str, "notes": [str]} for a source folder."""
    limits = limits or DEFAULT_LIMITS
    source = Path(source).resolve()
    if not source.is_dir():
        raise ProjectError("The source folder is not available.")
    try:
        files = scan.walk(source, set(), limits.max_source_entries)
        report = scan.scan(source, max_entries=limits.max_source_entries,
                           max_source_bytes=limits.max_source_file_bytes,
                           max_read_bytes=limits.max_source_read_bytes)
    except scan.ScanLimitError as exc:
        raise ProjectError(str(exc)) from exc
    budget = scan.ReadBudget(source, limits.max_source_read_bytes)
    notes: list[str] = []

    texts: dict[Path, str] = {}

    def text_of(path: Path) -> str:
        if path not in texts:
            texts[path] = scan.read(path, budget, limits.max_source_file_bytes).replace("\r\n", "\n")  # Windows
        return texts[path]

    def relative(path: Path) -> str:
        return path.relative_to(source).as_posix()

    def usable(path: Path) -> bool:
        name = relative(path)
        return (not path.is_symlink() and ";" not in name and "\n" not in name
                and not any(part.lower() in NOT_GAME for part in Path(name).parts[:-1]))

    all_sources = sorted(p for p in files if p.suffix.lower() in SOURCE_EXT)
    sources = [p for p in all_sources if usable(p)]
    if len(sources) < len(all_sources):
        notes.append(f"{len(all_sources) - len(sources)} source file(s) in test, documentation or other-platform "
                     "folders were left out.")
    if not sources:
        raise ProjectError("No C or C++ source files were found to build.")

    with_main = [p for p in sources if _MAIN.search(scan.strip_comments(text_of(p)))]
    if len(with_main) > 1:
        # Prefer the program that draws: the one that includes SDL, then the shortest path.
        keep = sorted(with_main, key=lambda p: ("SDL" not in text_of(p), len(relative(p).split("/")), relative(p)))[0]
        sources = [p for p in sources if p == keep or p not in with_main]
        notes.append(f"Several files define main(); only {relative(keep)} is built. Left out: "
                     + ", ".join(relative(p) for p in with_main if p != keep)[:300])
    elif not with_main:
        notes.append("No main() was found, so the link step will probably fail.")

    code = "\n".join(scan.strip_comments(text_of(p)) for p in files
                     if p.suffix.lower() in SOURCE_EXT | HEADER_EXT and usable(p))
    sdl = any(d["id"] == "sdl2" for d in report["dependencies"])
    added_files, added_notes = _added_code(code, folder) if sdl else ({}, [])
    helps = bool(added_files)  # the screen and buttons; saves and memory are added to every draft
    added_files.setdefault(ADDED_SETTINGS, settings_text())
    added_files.update(_runtime("vitaforge_files.c", "vitaforge_files.h", "vitaforge_heap.c"))

    include_dirs = sorted({relative(p.parent) for p in files if p.suffix.lower() in HEADER_EXT and usable(p)})

    dependencies = [d for d in report["dependencies"]]
    wanted = [d["id"] for d in dependencies if d["id"] in PKG_MODULES]
    for dependency in dependencies:
        if dependency["status"] not in ("available", "header-only"):
            notes.append(f"{dependency['name']}: {dependency['status']}. {dependency.get('note') or ''}".strip())
        elif dependency["id"] not in PKG_MODULES:
            notes.append(f"{dependency['name']} was detected but the draft does not link it.")
    if report.get("graphics") and any("OpenGL" in str(item) for item in report["graphics"]):
        notes.append("The game uses OpenGL, which this draft does not set up (it needs vitaGL).")

    name = re.sub(r"[^A-Za-z0-9 ._-]", "", name or source.name).strip(" .") or "game"
    version = None
    configure = source / "configure.ac"
    if configure.is_file():
        found = re.search(r"AC_INIT\(\s*\[?([^],)]+)\]?\s*,\s*\[?([^],)]+)", text_of(configure))
        if found:
            name, version = found.group(1).strip(), found.group(2).strip()
    name = re.sub(r"[^A-Za-z0-9 ._-]", "", name)[:40] or "game"
    title_id, data_folder = draft_ids(name, identity or draft_identity(source))
    notes.insert(0, f"This draft has its own title ID ({title_id}). Build settings it recognises as used for saving or "
                    f"configuration, and any that name a folder on the Vita, point to ux0:data/{data_folder}. A game "
                    "with a fixed save path in its own code can still reach real saves.")

    defines: dict[str, str | None] = {}
    unclear: list[str] = []
    moved: list[str] = []
    if version:
        defines.update(PACKAGE_NAME=f'"{name}"', PACKAGE_VERSION=f'"{version}"', VERSION=f'"{version}"')
    for build_file in sorted(p for p in files if p.name in ("Makefile", "Makefile.am", "configure.ac") and usable(p)):
        content = text_of(build_file)
        # Plain names such as configdir=.game, as opposed to paths built from other variables.
        names = dict(re.findall(r"(?m)^(\w+)=([^\s$`\"'/;()]+)[ \t]*$", content))
        if build_file.name == "configure.ac":  # unindented flag lines only; indented ones are per platform
            content = "\n".join(line for line in content.splitlines() if re.match(r"(C|CXX|CPP)FLAGS\+?=", line))
        for found in _DEFINE.finditer(re.sub(r'\\+"', '"', content)):
            key, value = found.group(1), found.group(2)
            if (key in ("DEBUG", "NDEBUG") or key in defines or key.startswith(("CMAKE_", "TARGET_", "WITH_"))
                    or _OTHER_PLATFORM.fullmatch(key)):
                continue
            if value is None:
                defines[key] = None
                continue
            quoted = '"' in value
            if not quoted and "$" in value:
                continue
            variable = re.fullmatch(r'=\\?"\$[({]?(\w+)[)}]?\\?"', value) if quoted else None
            variable = variable.group(1) if variable else ""
            folder_name = names.get(variable, "").lstrip(".")
            written = value[1:].strip("\\\"'" if quoted else "'")
            text = "unknown" if "$" in written else written
            use = _use(key, variable, written)
            if quoted and re.search(r"DIR|PATH|PREFIX", key):
                # NAME: a folder's name, which the code puts after another path, rather than a path.
                is_name = key.endswith("NAME") and bool(re.search(r"DIR|PATH", key))
                if use == "written":
                    if not _VITA_PATH.search(text):  # a path keeps its shape, and is moved below
                        text = data_folder if folder_name or is_name else f"ux0:data/{data_folder}"
                elif is_name:
                    text = folder_name or ("data" if "$" in written else written)
                else:  # where the package puts the folder, if it is one of the source's
                    packaged = folder_name and folder_name.lower() not in ("data", "assets")
                    text = f"app0:data/{folder_name}" if packaged and (source / folder_name).is_dir() else "app0:data"
                if use is None and not _VITA_PATH.search(text):
                    was = _VITA_PATH.search(written)
                    unclear.append(f"{key}={text}" + (f" (was {was.group(0)})" if was else ""))
            own = _VITA_PATH.sub(lambda path: _in_own_folder(path.group(0), data_folder), text)
            if own != text and use != "written":
                moved.append(f"{key} (was {_VITA_PATH.search(text).group(0)})")
            defines[key] = f'"{own}"' if quoted else own
    warnings = []
    if moved:
        warnings.append(
            "Settings moved for safety: they named folders a real port may use, and their names do not show whether "
            f"the game writes there, so they now point into ux0:data/{data_folder}. If the game only reads one, copy "
            f"its files there, or put the old path back in {folder}/CMakeLists.txt (the game can then change what "
            f"is in it): {', '.join(sorted(moved))}"[:1000])
    if unclear:
        warnings.append(
            f"VitaForge cannot tell what the game uses these for. Check them in {folder}/CMakeLists.txt: saving to "
            "one may fail, and a game that adds a folder name to ux0:data/ itself can change a real port's files: "
            f"{', '.join(sorted(unclear))}"[:1000])
    added_notes += _file_notes(code, folder, f"ux0:data/{data_folder}", sdl)
    fixed = []
    for path in sorted(p for p in files if p.suffix.lower() in SOURCE_EXT | HEADER_EXT and usable(p)):
        named = sorted(set(_VITA_PATH.findall(scan.strip_comments(text_of(path)))))
        if named:
            fixed.append(f"{relative(path)} ({', '.join(named[:3])})")
    if fixed:
        warnings.append(
            "Vita folders written in the game's own code, which VitaForge does not change. If the game saves there, "
            "testing this draft can change a real port's files: back those folders up first, or change the path in "
            f"these files: {'; '.join(fixed[:6])}"[:1000])
    notes[1:1] = warnings + added_notes  # beside the first note, since the report shows only the first few
    if defines:
        notes.append("Settings taken from the project's makefiles, to check: "
                     + ", ".join(f"{k}={v}" if v is not None else k for k, v in sorted(defines.items()))[:400])

    # A data folder holds no code and sits next to code (or at the top).
    code_dirs = {p.parent for p in files if p.suffix.lower() in SOURCE_EXT | HEADER_EXT}
    has_code = set()
    for holder in code_dirs:
        while holder != source and holder.is_relative_to(source):
            has_code.add(holder)
            holder = holder.parent
    data_dirs: dict[Path, str] = {}
    for path in sorted(files):
        if BUILD_FILES.match(path.name) or path.is_symlink() or ";" in relative(path) or "\n" in relative(path):
            continue
        parts = Path(relative(path)).parts[:-1]
        if not parts or any(part.lower() in NOT_DATA or part.startswith(".") for part in parts):
            continue
        current = source
        for part in parts:
            current = current / part
            if current not in has_code:
                target = "data" if current.name.lower() in ("data", "assets") else f"data/{current.name}"
                data_dirs.setdefault(current, target)
                break
    if data_dirs:
        notes.append("Folders packaged as game data: " + ", ".join(relative(p) for p in data_dirs)[:300])
    else:
        notes.append("No game data folder was found. If the game needs data files, add them to the package.")
    notes.append(f"Game files the source does not include can be put in this project's {folder}/{ADDED_DATA} "
                 "folder; the next build packages them as data/.")
    unchanged = "paths" if helps else "controls, paths and screen size"
    notes.append(f"No LiveArea artwork was added, and {unchanged} in the game's own code are unchanged.")

    languages = "C CXX" if any(p.suffix.lower() != ".c" for p in sources) else "C"
    lines = [
        "# Draft Vita build written by VitaForge from the source folder. It does not change the game's code.",
        "# Edit it as the port progresses: VitaForge does not overwrite this file.",
        "cmake_minimum_required(VERSION 3.16)",
        f"project(game {languages})",
        'include("$ENV{VITASDK}/share/vita.cmake" REQUIRED)',
        "",
        "add_executable(game",
        *[f"  {_quote(relative(p))}" for p in sources],
        ")",
        "",
        *_files_cmake(f"ux0:data/{data_folder}", sdl),
    ]
    if helps:
        lines += [
            "",
            "# Screen scaling and buttons-to-keys, set in vitaforge-draft/settings.txt. The header renames the",
            "# game's SDL calls so they pass through that code; the game's files are not changed.",
            f'add_library(vitaforge_draft STATIC "${{CMAKE_SOURCE_DIR}}/{ADDED_CODE}/vitaforge_draft.c")',
            'target_include_directories(vitaforge_draft PRIVATE "$ENV{VITASDK}/arm-vita-eabi/include/SDL2")',
            "target_compile_options(vitaforge_draft PRIVATE -std=gnu11)",
            f'target_compile_options(game PRIVATE "--include=${{CMAKE_SOURCE_DIR}}/{ADDED_CODE}/vitaforge_draft.h")',
        ]
    lines += ["target_include_directories(game PRIVATE",
              *[f"  {_in_source(d)}" for d in include_dirs],
              *(['  "$ENV{VITASDK}/arm-vita-eabi/include/SDL2"'] if "sdl2" in wanted else []),
              ")"]
    # Desktop Linux compilers expose GNU functions by default; code written there may rely on it.
    lines += ["target_compile_definitions(game PRIVATE", "  _GNU_SOURCE",
              *[f"  {_quote(k if v is None else f'{k}={v}')}" for k, v in sorted(defines.items()) if k != "_GNU_SOURCE"],
              ")"]
    lines += [
        "# Older C code: GCC 14 and later reject these by default.",
        "target_compile_options(game PRIVATE",
        '  "$<$<COMPILE_LANGUAGE:C>:-std=gnu17>"',
        '  "$<$<COMPILE_LANGUAGE:C>:-Wno-incompatible-pointer-types>"',
        '  "$<$<COMPILE_LANGUAGE:C>:-Wno-int-conversion>"',
        '  "$<$<COMPILE_LANGUAGE:C>:-Wno-implicit-function-declaration>"',
        ")",
    ]
    extra = []
    for library in wanted:
        extra += [name for name in EXTRA_LIBS.get(library, []) if name not in extra]
    if wanted:
        lines += [
            "",
            "find_program(PKG_CONFIG pkg-config REQUIRED)",
            'set(ENV{PKG_CONFIG_LIBDIR} "$ENV{VITASDK}/arm-vita-eabi/lib/pkgconfig")',
            'set(ENV{PKG_CONFIG_PATH} "")',
            f'execute_process(COMMAND "${{PKG_CONFIG}}" --static --libs-only-l {" ".join(PKG_MODULES[w] for w in reversed(wanted))}',
            "  OUTPUT_VARIABLE libs OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)",
            'separate_arguments(libs UNIX_COMMAND "${libs}")',
        ]
    if extra:
        lines += [f"foreach(name {' '.join(extra)})",
                  '  if(EXISTS "$ENV{VITASDK}/arm-vita-eabi/lib/lib${name}.a")',
                  "    list(APPEND libs -l${name})",
                  "  endif()",
                  "endforeach()"]
    lines += [
        'target_link_options(game PRIVATE "-L$ENV{VITASDK}/arm-vita-eabi/lib")',
        "target_link_libraries(game PRIVATE",
        *(["  SDL2main"] if "sdl2" in wanted else []),
        '  "-Wl,--start-group"', *(["  vitaforge_draft"] if helps else []),
        *(["  ${libs}"] if wanted else []),
        *(["  SceCtrl_stub"] if helps else []), "  SceLibKernel_stub m", '  "-Wl,--end-group"',
        ")",
        "",
        "vita_create_self(game.self game)",
        "set(added_data)",
        f'if(EXISTS "${{CMAKE_SOURCE_DIR}}/{ADDED_SETTINGS}")',
        f'  list(APPEND added_data FILE "${{CMAKE_SOURCE_DIR}}/{ADDED_SETTINGS}" vitaforge-settings.txt)',
        "endif()",
        f'if(IS_DIRECTORY "${{CMAKE_SOURCE_DIR}}/{ADDED_DATA}")',
        f'  list(APPEND added_data FILE "${{CMAKE_SOURCE_DIR}}/{ADDED_DATA}" data)',
        "endif()",
        f"vita_create_vpk(game.vpk {title_id} game.self VERSION 01.00 NAME {_quote(name)}",
        *[f"  FILE {_in_source(relative(p))} {_quote(target)}" for p, target in data_dirs.items()],
        "  ${added_data}",
        ")",
    ]
    return {"cmake": "\n".join(lines) + "\n", "files": added_files, "title_id": title_id, "name": name, "notes": notes,
            "sources": len(sources)}
