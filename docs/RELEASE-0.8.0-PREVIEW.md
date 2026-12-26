# VitaForge 0.8.0 preview

This version drafts better Vita builds, gives them controls that suit the game, and lets you connect your own AI and chat with it about your game.

**Nothing in this release has been tested on a physical Vita.** This is an early preview: many games will not build or run without changes to their code.

**The AI features are experimental.** Only DeepSeek has given real answers in VitaForge so far. ChatGPT, OpenAI and Claude answers are untested. If you let an AI fix a build, **nobody checks its code before it is built and run.** **Try to fix it** has not had a real run on this final version.

![The main screen: Check, Build, Test and AI chat side by side, with the project's files and latest result below](../vitaforge/docs/images/tools.png)

## New

### Drafted builds

- **Home screen pictures,** made from the game's own icon and title picture, or a plain tile with its first letter. You can use your own instead.
- **Less to add by hand.** A draft now copes with header names in the wrong capitals, adds TinyXML if the game needs it, writes a `config.h`, and lets the game find its data folders by the names it uses. It names other missing libraries.
- **Controls that suit the game.** VitaForge looks at the keys and clicks the game reads, then picks a layout for a keyboard game, a mouse game or both. Touch works as a click, and the sticks can move a pointer. If the guess is wrong, use **Change controls** in the **Build package** window.

### Your own AI (experimental)

It is off until you connect one, and VitaForge contacts it only when you press a button that says so.

- **AI chat** is a new page in every project, beside **Tools** and **Results**. Ask about the game or its latest result, and reply as in any chat. Each project has one chat, with **Clear chat** and a **Chat log**. **Ask an AI** in a result opens it with that result. You can still copy a question into any AI, or connect ChatGPT, OpenAI, Claude or DeepSeek and get the answer in VitaForge.
- **Try to fix it** lets your AI change a copy of the game's code and build again, up to a number of tries that you choose. You see each change, and can undo them all. The game's own folder is never changed. While such a build runs, Linux stops it from opening your own files. The [desktop guide](../vitaforge/README.md) says what that does not cover.
- ChatGPT needs a Plus or Pro plan. The others need an API key that you pay for. The window shows the highest expected cost first.

### The app

- **Remove project** takes a project off the list, and can move its files to the Recycle Bin if you ask. The game's own folder is left alone.

![A failed build: what went wrong, the Try to fix it and Ask an AI buttons and the full report](../vitaforge/docs/images/failed-build.png)

Star Hopper is a made-up game with an example build error.

## Fixed

- A package without home screen pictures was shown as having blockers, though it may still run.
- A garbled picture could flash for a moment when a drafted game changed screens. SDL's Vita renderer could overwrite a picture that was still being drawn.
- **Check files** left out code in folders with names such as `data` or `game`, without saying so. It now reads that code, and lists anything it didn't read.
- One source file over 2 MiB stopped the whole check. It is now left out and named.
- A separate tool in the game's source, such as an image converter, could be reported as blocking the game.
- One saved result that Windows refused to open could stop VitaForge from starting. Results saved while VitaForge ran as administrator could end up like that.
- A large program with the 192 MB memory setting could be too big to start. The game now gets less memory, and the report says so.
- Several messages in checks, drafts and emulator tests are clearer.

Your projects and saved reports work as before. **A game you have already drafted keeps its old draft.** To get the improvements, start a new project for it. You can also delete its `CMakeLists.txt` in the project's `vita-port` folder, but that loses any edits you made to it.

## Coming next: Endless Sky

[Endless Sky](https://endless-sky.github.io/), an open-source space trading and combat game, is being ported to the Vita with VitaForge's help. **It runs in the Vita3K emulator only so far, and has not been tried on a real Vita.** It is not part of this release, and there is no date for it. It will have its own page with its source code, as the game's licence requires.

![The Endless Sky shipyard at the Vita's screen size, with a shuttle for sale and the player's own ship](images/endless-sky-vita.png)

The shipyard, with larger text for the Vita. This picture was drawn by the port's code on Linux, not taken on a Vita. It shows [Endless Sky](https://github.com/endless-sky/endless-sky) by Michael Zahniser and contributors. The ship art is by Michael Zahniser, detailed by Becca Tommaso, under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), as is this picture. It is not covered by VitaForge's MIT License.

## Before you use it

- **Building and testing run code on your PC.** Only a build that includes an AI's changes is limited; other builds and tests have no sandbox. Only build source and test packages that you made or trust. See the [security policy](../SECURITY.md).
- **An AI's code is not checked by anyone.** VitaForge accepts only C and C++ files and a few checked settings. If a game has its own Vita build, that build can run programs on your PC, and an AI's change could be part of one.
- **Try to fix it sends the game's code as it is written** to the AI company you chose. **Ask an AI** takes out private details that it recognises, but it can miss some. Read the text first.
- **Testing replaces an installed game with the same title ID** in Vita3K, and a game can change its saves. Back up anything you care about.
- **You need your own tools.** Building needs VitaSDK and Python 3.12 or newer, in WSL on Windows. Testing needs Vita3K. The [desktop guide](../vitaforge/README.md) has the steps.

## What was tested

### On a PC

| Where | Passed | Skipped | Failed |
|---|---:|---:|---:|
| Desktop app, Linux, Python 3.12, with VitaSDK | 514 | 8 | 0 |
| Desktop app, Windows, Python 3.13, on GitHub's test machine | 449 | 73 | 0 |

The core is unchanged since 0.7.0, where all 667,370 checks passed on both 32-bit and 64-bit x86. They were not run again.

Tests are skipped when they need the other system, VitaSDK or optional packages. The AI tests use stand-ins and contact no real service.

**On the maintainer's Windows PC,** during development and before the last changes:

- Gigalomania's untouched source was built from the app, with nothing added by hand.
- DeepSeek answered a question about a failed build, and used **Try to fix it** to get PipeWalker to build. That took three small changes.
- Signing in with ChatGPT worked, but it had reached its usage limit, so it gave no answer.

A version just before the final one was then installed on that PC. It opened, the protection for builds with an AI's changes passed its test in WSL (9 of 9 checks), PipeWalker no longer showed five false blockers, and the new AI chat with **Clear chat** and **Chat log** worked. After that, only the version number, the pictures, one line of a test script and the documents changed. **Try to fix it** has not had a real run on this version.

**The setup guide has not been tried on a clean Windows PC yet.** If a step doesn't work for you, please report it.

### In Vita3K

These are development versions, not the final one. A mouse stood in for touch.

| Game | Where | Result |
|---|---|---|
| Gigalomania | Windows | Starts, and can be clicked through with sound. The garbled picture was seen here, before the fix |
| Gigalomania | Linux | An island was played, and a changed setting was kept. The garbled picture showed 4 times in 30 screen changes before the fix, and never after it |
| PipeWalker, with DeepSeek's changes | Windows and Linux | Playable with clicks and buttons, using a package built on Linux with the new controls |
| Sopwith | Linux | Starts. It flies with unusual keys, which had to be set by hand in **Change controls** |
| Mirror Magic | Linux | Starts |

The fix for garbled pictures has not been checked in Vita3K on Windows. Home screen pictures pass the format check, but have not been seen on a home screen. OpenTyrian and LBreakoutHD were not repeated: see the [0.7.0](RELEASE-0.7.0-PREVIEW.md#in-vita3k) and [0.7.1](RELEASE-0.7.1-PREVIEW.md#in-vita3k) notes.

### On a physical Vita

Nothing has been tested.

## Reviews

A different AI model read most of the new code, and a separate session that did not write it checked each finding. The faults that mattered were fixed. In one case, the drafted build improvements, the model ran out of room before giving its answer, so only its notes were checked. Fixes made after a review were not all reviewed again.

The AI features also had a security review by a separate AI session. It found that an AI's code could read private files during a build, and that signing in with ChatGPT showed no privacy notice first. Both are fixed, and it passed the fix and the later changes.

**No outside person has reviewed any of it.**

## Known problems

### Your own AI

- ChatGPT, OpenAI and Claude answers have not been tried for real.
- **Try to fix it** suits small problems. One larger game was too much for it. It only fixes builds, not games that crash.
- The checks on what an AI's new code contains can be got round. What keeps your files safe is the limit on the build, which does not cover the network, programs already running (such as Docker or an SSH agent), or what the finished game does. A game with its own Vita build can run helper programs, and an AI's change to one can change the permissions of your files, or empty one on older Linux kernels.
- **Where Linux can't limit a build (Landlock is missing), VitaForge won't build with an AI's changes.**
- The highest cost is an estimate. Text with many symbols or Chinese characters can cost a few cents more.
- On Linux, keys and sign-ins are forgotten when VitaForge closes.
- **Ask an AI** can miss a private detail, such as a name the game prints.
- While an AI window is open, you can't answer the question about a slow install. Close that window first.
- Two open VitaForge windows that renew a ChatGPT sign-in at the same moment can sign you out.

### Building and testing

- Drafted builds have no OpenGL setup. Vita builds that use a Makefile can't be run.
- The controls are a guess from the game's code, and can be wrong. Mouse look, as in a 3D shooter, and typing text are not provided. There is no pointer for games that don't draw with SDL's renderer.
- Games that ask for true fullscreen at another size aren't scaled.
- **Saving works for ordinary C, C++ and SDL file calls only.** Full paths such as `ux0:` written in the game's code, the Vita's own `sce` file calls and temporary files made with `mkstemp` or `tmpfile` are not redirected. Renaming a folder that is in the package is refused.
- The 192 MB memory limit has not been checked on a physical Vita.
- A game with its own function called, for example, `truncate` or `access` can crash, because calls to it are redirected too.
- The game's own SDL log messages still go to `SDL_Log.txt`, a file that other games also use.

### The app

- If the recent projects list itself is damaged, it shows as empty and is replaced when you open a project. The projects are not harmed, and **Open project** adds them again.
- Results that an earlier version saved as administrator stay locked. VitaForge opens anyway and says so.
- If VitaForge is closed by force during an install and can't tell whether it has ended, it leaves Vita3K open for you to close.

### Checking files

- More than 128 MiB of source and JPEG pictures stops the check.
- The Vita warnings can miss code after `//` inside quoted text, and can warn about `(SDL_Texture*)NULL` when nothing is wrong.
- Text such as `"data/*"` can hide the code after it, because `/*` is read as the start of a comment.
- Optional code can be reported as a blocker, such as Direct3D in a game that also has OpenGL.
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

VitaForge's own code is under the MIT License. The bundled ps-vita-porter code is also MIT and keeps its own notices. The bundled TinyXML code is under the zlib licence.
