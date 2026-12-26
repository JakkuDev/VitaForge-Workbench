# VitaForge 0.7.1 preview

This version makes the desktop app easier to use and fixes the faults found while testing 0.7.0.

**Nothing in this release has been tested on a physical Vita.** This is an early preview: many games will not build or run without changes to their code.

![The main screen: Check, Build, Test and Get help side by side, with the project's files and latest result below](https://github.com/JakkuDev/VitaForge-Workbench/raw/v0.7.1-preview/vitaforge/docs/images/tools.png)

## New

- **A clearer window.** Check, Build, Test and Get help are always shown. The suggested next step is highlighted, and a tool you can't use yet says what it needs. **Overview** is now **Tools**, and **Inspections** is now **Results**.
- **Results that start with the outcome.** Each one opens with how it went, and a failed build or test shows what went wrong above the full report. The three exports are now one **Save report** menu.
- **Copy for AI.** When a build or test fails, VitaForge writes a question with the error, a few details and a short part of the log. You can read and edit it, then paste it into any AI you use. **VitaForge isn't connected to any AI and sends nothing.**

![A failed build: what went wrong, the Copy for AI button and the full report](https://github.com/JakkuDev/VitaForge-Workbench/raw/v0.7.1-preview/vitaforge/docs/images/failed-build.png)

Star Hopper is a made-up game with an example build error.

## Fixed

All six faults found while testing 0.7.0:

- Two windows saving the same project at the same moment could drop a report from the history. They now take turns.
- **Test in emulator** did nothing for a package with a damaged `param.sfo` file. It now says that the package is damaged.
- A window that was out of date kept failing without saying why. It now says what changed and reloads the project.
- Closing VitaForge by force could leave temporary folders behind, and Vita3K open. Work now stops by itself, and leftover folders are removed at the next start.
- Some expected errors showed a code name.
- The recent projects list didn't scroll, and history entries were cut off.

A review found more faults, which 0.7.0 also has:

- If Windows blocked the project list for a moment, or two windows changed it at once, projects could disappear from the list. The projects themselves were not harmed.
- A finished result could be thrown away if Windows wouldn't delete a temporary folder, or if you closed the window during a run that couldn't be cancelled.
- After a build, a message could say that the result wasn't saved when it was.
- VitaForge didn't start if an added file was on a drive or share that wasn't working.
- **Test in emulator** did nothing for some other kinds of damaged package.

Your projects and saved reports work as before.

## Before you use it

- **Building and testing run code on your PC, with no sandbox.** Only build source and test packages that you made or trust. See the [security policy](../SECURITY.md).
- **Testing replaces an installed game with the same title ID** in Vita3K, and a game can change its saves. Back up anything you care about.
- **Read the Copy for AI text before you paste it.** VitaForge takes out private details that it recognises, but it can miss some.
- **You need your own tools.** Building needs VitaSDK, in WSL on Windows. Testing needs Vita3K. The [desktop guide](../vitaforge/README.md) has the steps.

## What was tested

### On a PC

| Where | Passed | Skipped | Failed |
|---|---:|---:|---:|
| Desktop app, Linux (WSL) | 274 | 44 | 0 |
| Desktop app, Windows, Python 3.13 | 244 | 74 | 0 |

The core is unchanged since 0.7.0, where all 667,370 checks passed on both 32-bit and 64-bit x86. They were not run again.

These ran just before the version number and screenshots were changed. The suite was run again on Linux after that, and none failed.

Tests are skipped when they need the other system, VitaSDK or optional packages. OpenTyrian was also checked and built from the Windows app with the last fixes, and two windows each opened a project without losing one from the list. The faults caused by Windows refusing a file are covered only by tests that simulate them.

Four programs saving to one project, and closed by force 24 times, lost none of 861 saved results on Linux. That was before the last fixes.

**The setup guide has not been tried on a clean Windows PC yet.** If a step doesn't work for you, please report it.

### In Vita3K

OpenTyrian was built and tested from the new window, and Copy for AI was tried after a failed build. The final version was then checked too: OpenTyrian built from it installed, started and finished the timed test in Vita3K.

The other game results are from 0.7.0 and were not repeated: see its [release notes](RELEASE-0.7.0-PREVIEW.md#in-vita3k).

### On a physical Vita

Nothing has been tested.

## Reviews

Separate AI sessions that did not write the code reviewed the new window, Copy for AI and the fixes. The last fixes, for the faults that this review found, were written by the session that reviewed it. A different AI model then read those fixes, without running them, and found only minor points. **No outside person has reviewed any of it.**

## Known problems

### Building and testing

- Drafted builds have no home screen art or OpenGL setup. Vita builds that use a Makefile can't be run.
- Games that ask for true fullscreen at another size aren't scaled.
- **Saving works for ordinary C, C++ and SDL file calls only.** Full paths such as `ux0:` written in the game's code, the Vita's own `sce` file calls and temporary files made with `mkstemp` or `tmpfile` are not redirected. Renaming a folder that is in the package is refused.
- The 192 MB memory limit has not been checked on a physical Vita.
- A game with its own function called, for example, `truncate` or `access` can crash, because calls to it are redirected too.
- The game's own SDL log messages still go to `SDL_Log.txt`, a file that other games also use.

### The app

- If the recent projects list itself is damaged, it shows as empty and is replaced when you open a project. The projects are not harmed, and **Open project** adds them again.
- **Copy for AI** can miss a private detail, such as a name the game prints.
- While the **Copy for AI** window is open, you can't answer the question about a slow install. Close that window first.
- If VitaForge is closed by force during an install and can't tell whether it has ended, it leaves Vita3K open for you to close.

### Checking files

- **Some code may be skipped without a message.** If the source has a top-level folder named `data`, `assets`, `res`, `resources`, `content`, `media`, `gfx` or `game`, one of them is treated as artwork and its code isn't read.
- One source file over 2 MiB stops the whole check. So does more than 128 MiB of source and JPEG pictures.
- The Vita warnings can miss code after `//` inside quoted text, and can warn about `(SDL_Texture*)NULL` when nothing is wrong.
- Text such as `"data/*"` can hide the code after it, because `/*` is read as the start of a comment.
- Optional code can be reported as a blocker, such as Direct3D in a game that also has OpenGL.
- A package without home screen pictures shows blockers, though it may still run.
- A project in a very long folder path may not save on Windows.
- Saved reports contain full paths, which usually include your user name. **Save report** doesn't warn you.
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
