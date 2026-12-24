# VitaForge 0.7.0 preview

VitaForge can now try to build a game for the PS Vita and test the result in the Vita3K emulator, all from the desktop app. The last public version, 0.6.1-rc2, could only inspect files.

**Nothing in this release has been tested on a physical Vita.** This is an early preview: many games will not build or run without changes to their code.

## New

- **Build package.** Attach a game's source folder and VitaForge builds a copy with your own VitaSDK, running in WSL on Windows. Your source folder is not changed. The finished package is saved in the project, ready to test.
- **Drafted Vita builds.** If the game has no Vita build, VitaForge writes a first draft for you. It suits simple SDL2 games. Each draft gets its own title ID and save folder.
- **Saving in drafted games.** Files a drafted game writes next to itself go to its own save folder. The draft also raises the memory limit to 192 MB, which you can change, and keeps VitaForge's messages in the game's own log file.
- **Screen and button help.** Drafted SDL2 games can have their picture scaled to the Vita's screen, and the Vita's buttons turned into key presses. You can switch off or change either one.
- **Test in emulator (Windows).** VitaForge installs a package in Vita3K, presses buttons on a timer, takes screenshots and saves the result with the log.
- **Vita warnings.** Source inspection now points out SDL code that is likely to fail once it runs on a Vita.
- **Image converter (experimental, command line).** It shrinks and compresses a game's images to save memory. The game's own code must be changed to use them, and the output has not been tried in Vita3K or on a Vita.

The report privacy fix from 0.6.1-rc2 is still in place. The core translator has not changed since that version.

## Fixed

A review of the original desktop app found four faults, which 0.6.1-rc2 also has:

- A small, deliberately harmful Vita package could use up the PC's memory when it was inspected.
- A deliberately harmful package could fill a project's file, so that no more inspections could be saved.
- A `vita.toml` file in a game's source could make VitaForge look in a folder outside that source. On Windows that could include a folder on another computer, which can send it a sign-in response for your account.
- With the same project open in two windows, attaching a file in one could remove inspections made in the other from the history. The saved reports stayed on disk.

If you inspect files from people you don't know, update from 0.6.1-rc2.

## Before you use it

- **Building and testing run code on your PC, with no sandbox.** Only build source and test packages that you made or trust. See the [security policy](../SECURITY.md).
- **Testing replaces an installed game with the same title ID** in Vita3K, and a game can change its saves. Back up anything you care about.
- **You need your own tools.** Building needs VitaSDK, in WSL on Windows. Testing needs Vita3K. VitaForge doesn't install them. The [desktop guide](../vitaforge/README.md) has the steps.

## What was tested

### On a PC

| Where | Passed | Skipped | Failed |
|---|---:|---:|---:|
| Desktop app, Linux (WSL) | 226 | 22 | 0 |
| Desktop app, Windows, Python 3.13 | 174 | 74 | 0 |
| Core, 32-bit and 64-bit x86 | 667,370 on each | 0 | 0 |

Tests are skipped when they need the other system, VitaSDK or optional packages.

The Windows app was also driven by a script that pressed its real buttons. Creating and reopening projects, inspecting every file type, all report exports, cancelling, time limits, recovery, Build package and Test in emulator worked, apart from the faults listed under [known problems](#known-problems). Creating a project and choosing a source folder were also checked by hand.

**The setup guide has not been tried on a clean Windows PC yet.** If a step doesn't work for you, please report it.

### In Vita3K

| What | Result |
|---|---|
| OpenTyrian, drafted by VitaForge | Fills the screen in its own proportions. The buttons and stick go from the title into a level, and the ship moves and fires. Music and effects sounded right. A saved game loaded after the game was reinstalled and reopened |
| LBreakoutHD, drafted by VitaForge | Builds, then crashes shortly after starting |
| Gigalomania, drafted by VitaForge | Playable. Mouse clicks, standing in for touch, landed where they were aimed, and music and effects sounded right. A changed setting was kept after reopening |
| Very slow installs, made slow on purpose | Finished with all files correct, with and without pressing Cancel |
| PC sleep during an install, simulated by freezing the programs | The install survived |
| A damaged package | The test ended in 11 seconds with the reason shown |
| Cancelling a test, its time limit, and closing the window during one | Vita3K closed as it should |

Gigalomania did not work from its source download alone. Two things were added by hand: the TinyXML library, and a small `sdl.h` file with settings for the Vita. None of the game's own files were changed.

OpenTyrian and Gigalomania were built and tested with this version's code, on Vita3K build 4725. The LBreakoutHD, slow install, sleep and damaged package checks used earlier development versions. Other Vita3K versions may behave differently.

### Not tested

- finger touch on a touchscreen
- the full time limits for builds and emulator tests, which were shortened by the script
- the Windows pickers for choosing a file and saving a report, the **Choose Vita3K…** button and the "Is Vita3K still installing?" window in this version
- save slots and autosave in Gigalomania
- the image converter's output in a game

### On a physical Vita

Nothing has been tested.

## Reviews

Separate AI sessions that did not write the code reviewed the new features, the core translator and the original desktop app. **No outside person has reviewed any of it.** None of the reviews used a physical Vita.

The previous roadmap promised the core and desktop reviews before new features. They came after the features were built, but before this release.

The core review ran about 266,000 single instructions and 1,375 random C programs on a PC and found no wrong translation. It found three faults around the translation, which are listed below and not fixed yet.

## Known problems

### Building and testing

- Drafted builds have no home screen art or OpenGL setup. Vita builds that use a Makefile can't be run.
- Games that ask for true fullscreen at another size aren't scaled.
- **Saving works for ordinary C, C++ and SDL file calls only.** Full paths such as `ux0:` written in the game's code, the Vita's own `sce` file calls and temporary files made with `mkstemp` or `tmpfile` are not redirected. Renaming a folder that is in the package is refused.
- The 192 MB memory limit has not been checked on a physical Vita.
- A game with its own function called, for example, `truncate` or `access` can crash, because calls to it are redirected too.
- The game's own SDL log messages still go to `SDL_Log.txt`, a file that other games also use.
- **Test in emulator** does nothing if the package's `param.sfo` file is cut short. The button gives no message.
- Closing VitaForge by force during a build or test leaves a temporary folder in `%TEMP%`. Vita3K stays open until the test's steps end.
- VitaForge may not tell you clearly when a library is missing from a game's source, or when a game needs to be told where its data is.
- There is no way to type text in a drafted game, such as a name for a high score.
- Pressing Triangle with Start sends Alt+Enter, which switches fullscreen in many PC games.
- A path written into a game's own code can still reach a real game's files in Vita3K. So can a build setting that contains `..` or a list of folders. The draft notes list the paths found, but the list can be incomplete.
- A build setting for a folder with a space in its name can be cut short, so the game may not find its files.
- If Vita3K shows no activity at all for five minutes during an install, VitaForge closes it. The installed game may then be incomplete, and VitaForge says so.

### The app

- Two windows with the same project open can drop a report from the history if they save at almost the same moment. The report stays on disk, and **Recover snapshot** brings it back.
- If one window changes an attachment, the other keeps failing to save until you reopen the project there. The message doesn't tell you to.
- Some error messages show a code name, such as `ProjectError`.
- The recent projects list doesn't scroll, and long history entries are cut off.

### Inspection

- **Some code may be skipped without a message.** If the source has a top-level folder named `data`, `assets`, `res`, `resources`, `content`, `media`, `gfx` or `game`, one of them is treated as artwork and its code isn't read.
- One source file over 2 MiB stops the whole inspection. So does more than 128 MiB of source and JPEG pictures.
- The Vita warnings can miss code after `//` inside quoted text, and can warn about `(SDL_Texture*)NULL` when nothing is wrong.
- Text such as `"data/*"` can hide the code after it, because `/*` is read as the start of a comment.
- Optional code can be reported as a blocker, such as Direct3D in a game that also has OpenGL.
- A package without home screen pictures shows blockers, though it may still run.
- A project in a very long folder path may not save on Windows.
- Exported reports contain full paths, which usually include your user name. The export buttons don't warn you.
- An email address in a game's text can still become a link in some Markdown viewers.

### Core translator

- **Translated code that uses more than about 3.3 KB of stack can give a wrong result and still report success.** The deep stack overwrites the input values. The Licar example uses far less.
- If an input is refused, a `translated.c` from an earlier run stays in the folder. Check that the translator succeeded before you build.
- A section of a type the translator doesn't recognise is ignored, even if it changes the code.
- Reading address 0 doesn't fail as it would in a real program, and code can't read its own bytes as data.

The [core guide](../v06/README.md#known-limits) has the details.

## Download

This release is source code only. It contains no Vita packages, game files or emulator.

VitaForge's own code is under the MIT License. The bundled ps-vita-porter code is also MIT and keeps its own notices.
