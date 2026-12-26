# VitaForge desktop guide

The desktop workbench helps you try to bring a game to the PS Vita. It checks a game's files, can build a Vita package from source code, and can test that package in the Vita3K emulator.

It does **not** convert Windows games automatically, and it does not install other tools for you. This is a preview, and nothing has been tested on a physical Vita. The separate experimental translator is not connected to it.

![The main screen: Check, Build, Test and AI chat side by side, with the project's files and latest result below](docs/images/tools.png)

![A failed build: what went wrong, the Ask an AI button and the full report](docs/images/failed-build.png)

Star Hopper is a made-up game with an example build error. The [start page](docs/images/start.png) is what a new user sees first.

## What you need

| To do this | You need |
|---|---|
| Check files | Windows with Python 3.13, or Linux with Python 3.12 or newer |
| Build a package | Also VitaSDK, in WSL on Windows |
| Test in the emulator | Windows, and Vita3K |

You can start by checking files and add the rest later.

**These steps have not been tried on a clean Windows PC yet.** If one doesn't work for you, please report it.

## Set up on Windows

### 1. Start the workbench

1. Install Python 3.13 from [python.org](https://www.python.org/downloads/). Keep the Python launcher (`py`) and Tcl/Tk options on.
2. Download this repository with **Code → Download ZIP** on GitHub, and unzip it.
3. Open the unzipped folder, the one that contains `README.md`. Right-click an empty space, choose **Open in Terminal**, and run:

   ```text
   py -3.13 -m pip install --target vitaforge/deps -r vitaforge/requirements.txt
   ```

   This installs `pefile`, the one package the workbench needs, inside the VitaForge folder.
4. Open the `vitaforge` folder and double-click `VitaForge.cmd`. A console window stays open behind the app and shows any errors.

### 2. Add building (optional)

1. Install WSL with Ubuntu by following [Microsoft's guide](https://learn.microsoft.com/en-us/windows/wsl/install).
2. In Ubuntu, run `python3 --version`. It must be 3.12 or newer. Ubuntu 24.04 is the version VitaForge has been used with.
3. In Ubuntu, install the basic tools:

   ```sh
   sudo apt update
   sudo apt install git curl cmake make pkg-config python3
   ```
4. Install VitaSDK in Ubuntu, not in Windows, by following the Linux steps in the [VitaSDK package manager guide](https://github.com/vitasdk/vdpm). Keep its usual folder, `/usr/local/vitasdk`, because VitaForge looks there.
5. Install the Vita libraries your game uses, as that guide explains. Most games VitaForge can draft need at least SDL2. If one is missing, the build report says which file could not be found.

### 3. Add emulator testing (optional)

1. Set up Vita3K by following its [quickstart](https://vita3k.org/quickstart), including the firmware.
2. Put it in `C:\Vita3K`, or choose `Vita3K.exe` in the test window later.
3. Close Vita3K before you start a test.

## Set up on Linux

Use Python 3.12 or newer with Tk installed. The emulator test is Windows only.

```sh
python3 -m venv .venv
.venv/bin/pip install -r vitaforge/requirements.txt
.venv/bin/python vitaforge/forge.py
```

Builds run directly on Linux, with the same tools as step 2 above. macOS should be able to check files in the same way, but it has not been tested.

## Your first project

1. Choose **New project** and pick where to keep it. VitaForge creates a folder there. To go back to a project later, choose it in the list or use **Open project**.
2. In **Tools**, under **Files**, choose a game's source folder, a Windows program (`.exe` or `.dll`) or a Vita package (`.vpk`).
3. Choose **Check files**. It reads the files without running them, for up to two minutes. With more than one file, a menu asks which to check. **Cancel check**, at the bottom, stops it, and nothing is saved.
4. **Results** opens with the result. Earlier ones are listed beside it. **Save report** saves a copy as text, Markdown or JSON.
5. With a source folder added, choose **Build package** to try a Vita build.
6. If that works, choose **Test in emulator** to run it in Vita3K.
7. If a build or test fails, its result says what went wrong. **Copy for AI** writes a question you can paste into any AI you use.

The four tools at the top are always shown. One that you can't use yet says what it needs, and the suggested next step is highlighted.

> **Steps 5 and 6 run code on your PC.** VitaForge asks first. Only build source and test packages that you made or trust, and back up any Vita3K saves you care about.

The rest of this page is the detail.

## Build package

With a source folder attached, **Build package** copies it, builds the copy with VitaSDK and, if that works, saves the VPK under the project's `packages/` folder and attaches it, ready to test. You confirm first: building runs the project's CMake scripts with your Linux user's access (which includes your Windows files), so only build source you wrote or trust. The source folder is not written to.

- A folder with its own Vita build (porter's `vita.toml`, or a `CMakeLists.txt` that creates a VPK) is built as it is. A CMake build in a subfolder counts too; if several folders have one, the build stops and a `vita.toml` with `[project] source_dir` chooses. Otherwise VitaForge writes a **draft** to `vita-port/<source>/CMakeLists.txt` in the VitaForge project and builds that. Each source folder has its own draft (a moved folder gets a new one), with its own title ID (starting `VFD`) and its own `ux0:data` folder. Folder settings recognised as used for saving or configuration point there, and so does every build setting that names a Vita path (`ux0:` and the other drives), whatever the setting is called, so the draft's settings cannot change a real port's files. If the game only reads from such a path, copy the files into the draft's folder, or put the old path back in the draft's `CMakeLists.txt`. Other folders the package provides (pictures, levels) point into the package, and anything unclear is listed in the draft notes. Vita paths written in the game's own code are listed with their files but not changed, so they can still reach real files. A draft saved earlier is built as it is, with a warning if it names a path outside its own folder. Edit it as the port progresses: it is never overwritten, and the source folder is not touched. Vita Makefiles are reported but cannot be run.
- The draft takes the C/C++ sources (leaving out tests and other platforms), headers, libraries the scanner recognises, settings from `configure.ac` and makefiles, and data folders. Game files the source does not include go in `vita-port/<source>/add-data/` and are packaged as `data/`. It suits single-program SDL2 games. It does not change the game's code or set up OpenGL, so a draft that builds may still not run properly.
- A draft fills in what a game written for a PC often lacks:
  - **Home screen pictures**, made at each build from the game's own icon and title picture (PNG, BMP or ICO, found by name), or a plain tile with its first letter. To use your own, put `icon.png` (square) or `background.png` (wide) in `vita-port/<source>/home-screen/` and build again. A finished `sce_sys/` folder there is used as it is, except pictures a Vita would refuse.
  - **Header names** written with other capitals than the real file (`sdl.h` for `SDL.h`), and standard C++ headers that older compilers did not insist on.
  - **TinyXML**, if the game needs it and the download leaves it out (`libraries/`). Another missing library is named in the build report, with where to put it.
  - **`config.h`**, for a game whose `configure` script would write one: from what the code asks about and what VitaSDK has. The script itself is not run.
  - **Data folders by the name the game uses.** `gfx/` is packaged as `data/gfx/` and `assets/` as `data/`, and both names work.
  - **A start option.** A game that accepts `windowed` is started with it, since only a window can be scaled. `arguments =` in `settings.txt` changes this.
  - **A home folder**, `home/` in the draft's `ux0:data` folder, for Linux games that save under `HOME`.
- Every draft adds code for saves and memory, without changing the game's files:
  - A file the game writes next to itself (a relative path or `app0:`, which is read-only on a Vita) goes to `saved/` in the draft's own `ux0:data` folder, and is read from there before the packaged one. This covers the C and POSIX file calls, so also C++ streams and SDL's file calls, and creating folders, deleting and renaming. A deleted or renamed packaged file is noted in `removed/`; a delete or rename fails if the note cannot be written, and renaming a folder that the package holds is refused. A save replaced by renaming a new file over it is set aside as `name#vfd-old` until the new one is in place, and put back at the next run if the game stopped in between. SDL's preference folder is `pref/` in the same folder. Full paths such as `ux0:` written in the game's code, the Vita's own `sce` file calls, `mkstemp` and `tmpfile` are not redirected.
  - The game may use 192 MB of memory (newlib gives 128 MB unasked; a Vita app has about 256 MB in all). `memory =` in `vita-port/<source>/vitaforge-draft/settings.txt` changes it, from 16 to 224. If the program itself is too large for that, the game gets less and the report says so. A game that sets `_newlib_heap_size_user` itself keeps its own value. Not measured on a physical Vita.
  - VitaForge's own messages go to `vitaforge-log.txt` in the draft's folder, not the shared `ux0:data/SDL_Log.txt`. The game's own `SDL_Log` calls are not changed.
- For SDL2 games the draft can also add optional helps, set in the same `settings.txt`. Change a line and build again.
  - `screen = fit` scales a window that is not 960x544 to fill the screen without stretching. A game that already fills the screen is left alone, and so is one that draws with SDL's software renderer, a window surface or its own OpenGL. A game that asks for true fullscreen (`SDL_WINDOW_FULLSCREEN`) at another size is given a 960x544 window by SDL, so it is not scaled.
  - `controls = keys` gives the buttons and sticks the jobs listed below it in the file: typing a key, a left, right or middle click, the mouse wheel, or moving a pointer that is drawn over the game. The draft starts with the layout that suits the game's code: a **keyboard game** (D-pad and left stick: arrows, or W, A, S and D if those are what it reads; Cross: Space; Circle: Escape; Start: Return), a **mouse game** (sticks and D-pad: pointer; Cross, Circle and Square: left, right and middle click; L and R: wheel; Select: Escape), or both (keyboard, with the right stick as the pointer, R as left click and L as right click). A button whose usual key the game never reads gets another common action key that it does read, if there is one. The guess can be wrong; **Change controls** in the Build package window changes any of it once a draft exists. It is off for games with SDL GameController support, which already know the Vita's buttons, and for games that read neither keys nor clicks. It switches off a game's plain joystick code, which expects a PC controller's layout. The pointer is not drawn if the game hides its cursor (it usually draws its own), and there is no pointer for games that do not draw with SDL's renderer. Mouse look, as in a 3D shooter, and typing text (such as a name entry screen) are not provided.
  - `touch = click` makes a touch a left click, as SDL does on phones but not on the Vita.

  The helps are in `vitaforge-draft/`, copied into the draft, and reach the game by renaming its SDL calls at build time; the game's files are not changed. A draft written before this does not have these (or saves and memory), or has an older copy: delete its `CMakeLists.txt` (after saving any edits) and build again. That replaces the added `.c` and `.h` files, including changes made to them, and keeps `settings.txt`; add a `memory =` line to an older one to change the memory.
- For games that draw with SDL's renderer, frames are kept apart. SDL's Vita renderer can overwrite a frame that is still being drawn, which shows as a mixed-up picture for a moment. A draft waits until the older frame has been read. It has no setting, and works with scaling on or off.
- On Windows the build runs in your default WSL distribution, or in the one holding the source or project if that is a `\\wsl.localhost` path (two different ones are refused). That distribution needs `python3` (3.12 or newer), CMake, `pkg-config` and VitaSDK in `~/vitasdk` or `/usr/local/vitasdk` (or wherever `VITASDK` points, but a value set only in your shell's start-up file is not seen when VitaForge starts the build from Windows). Nothing is downloaded or installed. On Linux it runs directly.
- The build itself is porter's `vita build` (bounded parallel jobs, timeouts, error summary). The report keeps the errors, `vita-build.log`, tool versions and hashes.
- **Cancel build** stops the compiler, including inside WSL.
- The temporary folder's name is kept out of the program, so identical source gives an identical `eboot.bin`. The VPK's own hash still differs between builds because the archive records times.

## Test in emulator (Windows)

With a VPK attached, **Test in emulator** installs and starts it in Vita3K, follows a short list of steps (wait, screenshot, press or hold a button), then closes Vita3K. You confirm first. Only run packages you built or trust: the game runs on your PC inside the emulator, the install replaces any copy with the same title ID, and the game may change its saves.

- Vita3K must be closed first. VitaForge looks for `C:\Vita3K\Vita3K.exe`, or choose it in the test window (`VITAFORGE_VITA3K` also works).
- Buttons follow your Vita3K keyboard bindings and are sent only to the game window. Leave that window unminimised so it can be captured.
- **Cancel test** saves nothing. An install in progress is finished first (see below for one that stops moving), because Vita3K deletes the old copy before unpacking the new one; then Vita3K is closed. A timeout and closing VitaForge do the same.
- The three-minute wait for the game window starts when the install finishes. Time the PC spends asleep is not counted by any of the test's waits.
- An install Vita3K reports as failed is ended. One that shows no sign of life for five minutes (nothing logged and next to nothing read or written) is given up, and Vita3K forced to close; the installed copy may then be incomplete.
- If Vita3K stays busy but for five minutes starts no new file and grows none, VitaForge cannot tell whether it is still installing. It asks you whether to keep waiting or close Vita3K, also after Cancel, and asks again five minutes after "Keep waiting".
- The test window says when the package's title ID is already installed. A game with a fixed save path in its own code can still reach real saves.
- The result is **Stayed up**, **Stopped** or **Did not start**, with screenshots, `vita3k.log`, the emulator version and the package hash. "Stayed up" does not mean the game looks, sounds or plays correctly, and says nothing about a physical Vita.

## Ask an AI

Every project has an **AI chat** page, beside **Tools** and **Results**. Ask anything about the game or its latest result, and reply as in any chat. **Ask an AI** in a result opens the chat with that result. If you have not connected an AI, **Copy question** copies your question for any AI you use.

![The AI chat: a question about a failed build, and an example answer](docs/images/ai-chat.png)

- The line above the message box names what goes with your message: the latest result (or the latest build or test, if it failed), or the game's name and files if there is none. **See what is sent** shows every word, and you can change or delete any of it. **Leave it out** sends only what you type, in that chat, until you press **Add it**. A result goes once, and again only when the AI no longer gets the part of the chat it was in.
- Nothing is sent until you press Enter or **Send**. The line under the box says who gets it and what it can cost.
- A failed build or test adds the error, a few details of the tools, at most 40 lines of the log and what to check first. Those lines can quote single lines of the game's code or messages. No file of the game is opened or included.
- VitaForge takes out what it recognises as private: your user name and PC name, full folder paths, email addresses, and passwords or keys written as `password=...`. It can miss some, such as a name the game prints. It does not take anything out of what you type.
- Text from the game and its tools is put between two marker lines, and the AI is told to treat it as information and not follow instructions in it. That lowers the risk but cannot rule it out, so check a suggestion before you use it.
- Each project has one chat, which goes on where you left it. **Clear chat** starts again on an empty page. **Chat log** shows everything ever said in the project, also from before a clear. Opening it sends nothing. **Try to fix it** still gives the AI its last answer about that build, also from a cleared chat.
- An AI has to be sent the chat again with every message. Once a chat is long (over 40,000 characters, with everything that was sent), your AI gets only the latest part, so that messages stay cheap. A line in the chat shows where that part starts.

### Connect your own AI

**This is experimental,** optional and off until you connect one. Choose **Connect your own AI** at the bottom left:

| AI | What you need | What a question costs |
| --- | --- | --- |
| ChatGPT | A Plus or Pro plan: **Continue with ChatGPT** opens your browser to sign in | Nothing extra; it counts towards your plan |
| OpenAI | An API key with credit, paid for separately from ChatGPT | Usually a few cents |
| Claude | An API key with credit from the Claude Console. Anthropic does not let other apps use a Claude plan such as Pro or Max | Usually a few cents |
| DeepSeek | An API key with credit | Usually less than 1 cent |

With none of these, **Copy question** still works with the free version of any AI. You can connect several and change between them with **Use another AI**. **Only DeepSeek has given real answers in VitaForge so far.** Signing in with ChatGPT has worked, but no answer from ChatGPT, OpenAI or Claude has been tried. Those were tested against stand-ins only.

- VitaForge contacts an AI service only when you press a button that says so: **Connect**, **Continue with ChatGPT**, **Sign out**, **Send** (or Enter in the message box), **Start with …** or **Keep trying** (the last two are under "Let an AI try to fix a build"). Each question is sent once. It is never sent again by itself or to another service instead. With a ChatGPT plan, VitaForge may first renew your sign-in.
- For a key, the chat gives a rough cost first, and each answer says what it cost. Both use the service's price on the date shown, so check its website if prices have changed. The length of an answer is limited, which is where the "at most" comes from.
- **What VitaForge keeps if you sign in with ChatGPT:** your ChatGPT account's email address, its id and a sign-in code, all from OpenAI. They are used only to show who is signed in and to send your questions, and go to nobody but OpenAI. VitaForge has no server of its own and collects nothing. The window says this before you sign in.
- For a ChatGPT plan, you can see and limit what VitaForge uses in ChatGPT's settings: **Manage usage** opens them.
- Each message is sent with everything said before it in the chat, or the latest part of a long chat, to the AI the page names.
- On Windows each key or sign-in is kept in Credential Manager under a name starting `VitaForge:`, encrypted for your Windows account. Other programs running as you could still read it. Elsewhere it is forgotten when VitaForge closes. It is never written to a project, a report or a log. **Remove key** or **Sign out** takes it off the PC. After signing out of ChatGPT, your account's id and the number that marks this copy of VitaForge stay, so that signing in again is seen as the same app.
- Answers here are advice only. VitaForge changes nothing because of one, unless you choose **Try to fix it**.
- Each service is a separate company, and its terms and privacy policy cover what you send. DeepSeek is based in China. Anthropic keeps questions to the Claude model used here for at least 30 days.

### Let an AI try to fix a build

**This is experimental, and only DeepSeek has been tried.** After a build that failed in the game's code, **Try to fix it** (beside **Ask an AI**, and above a chat about that build) lets your connected AI change the code itself. It suits small problems, such as a missing file, a Windows-only call or a library that was not linked. A game that needs its graphics or a large library replaced is too much for it.

1. The window shows the first message, the most it can cost and how many tries it gets (1, 3 or 5). Nothing is sent until you press **Start with …**.
2. The AI may ask to see parts of the game's code, then suggests a change. VitaForge makes the change on a copy, shows it, and builds again. If the build still fails, the AI gets the new error.
3. It stops when the build works, when the tries, the questions (two for each try, and one more) or the cost shown are used up, when the AI gives up, or when you press **Stop**. **Keep trying** allows the same number again.

- **The game's folder is never written to.** The changed files are in the project's `ai-fixes/` folder, and every later build puts them on top of its own copy. **See AI changes**, in **Tools**, shows them all, and **Undo all changes** deletes them. A package that was already built stays.
- **This sends the game's code as it is written**, unlike **Ask an AI**. Private details are taken out of the error and the log, not out of the code. **See everything sent** shows every word, and `.vitaforge/ai-fixes/<inspection-id>.txt` keeps it.
- The AI can only change or add C and C++ files inside the source. It cannot touch build files or scripts, because a build runs those with your access. In a drafted build it can also ask for a library, a source file to be left out, or a simple setting; VitaForge checks these and writes them itself. VitaForge also refuses new code that plainly includes files from outside the game, adds assembly code or names Vita paths such as `ux0:`. That check can be got round, so it is not what protects your files.
- **A build with an AI's changes can't open your own files.** Linux itself (its Landlock feature) lets such a build open only its temporary copy of the game, VitaSDK and the system's tools. If the build asks for another file, it is refused, the AI is stopped, and nothing about that build is sent. Where Linux can't do this, VitaForge doesn't run the build. This does not limit the network, programs that are already running (such as Docker or an SSH agent, if a build script talks to them), or what the finished game does when you run it. If the game has its own Vita build that runs helper programs or scripts, an AI's change to one of those can still do some harm, such as changing the permissions of your files, or emptying one on older Linux kernels. That is one more reason to use only source you wrote or trust.
- **Nobody checks the AI's code before it is built and run.** VitaForge refuses some kinds of change, but it can't tell what the code does. Only use this on source you trust. A build that works has not been run: the window says so and, on Windows, offers **Test in emulator**, which starts only when you confirm it. Read the AI's reasons too, in case something was left out.
- A build still runs the game's own build scripts, as **Build package** does.

## Where your files are kept

Each project stores local state under `.vitaforge/`:

- `.vitaforge/project.json` — project metadata, attachments and report history.
- `.vitaforge/reports/<inspection-id>/result.json` — structured inspection result.
- `.vitaforge/reports/<inspection-id>/report.md` — readable Markdown report.
- `.vitaforge/reports/<inspection-id>/report.txt` — plain-text report.
- `.vitaforge/ai-answers/<chat-id>.json` — the AI chat, with a new file after each clear: everything that was sent, and the answers.
- `.vitaforge/ai-fixes/<inspection-id>.txt` — everything said while an AI tried to fix that build.

`.vitaforge/.gitignore` ignores local state if the project folder is a Git repository. Recent projects are remembered in the desktop config folder (`%APPDATA%\VitaForge` on Windows, `$XDG_CONFIG_HOME/vitaforge` or `~/.config/vitaforge` on Linux). Set `VITAFORGE_CONFIG_DIR` to override it.

Inspection capabilities are labelled **supported**, **experimental**, **unsupported** or **unknown**. Compatibility findings are separated from blockers, and package validation is not presented as emulator or hardware evidence. If a project folder contains a `vita.toml`, VPK inspection cross-checks it read-only.

If VitaForge exits after publishing a snapshot folder and before registering it in the project, open **Results → Recover a result** and select the finalized folder inside `.vitaforge/reports/`. Recovery requires all three report files. Incomplete folders and already registered snapshots are preserved.

**Remove project**, beside the project's name, takes a project off the list after asking. Its files stay unless you also tick **Also move its files to the Recycle Bin**. Then what VitaForge made goes (`.vitaforge/`, `packages/`, `vita-port/` and `ai-fixes/`), and the project folder too if nothing else is in it. Anything else in the folder stays, and so do the game's own files. VitaForge never deletes a project's files for good by itself: the choice is not offered on a drive without a Recycle Bin (network, WSL and most USB drives), and if Windows cannot recycle something it asks you first. A project whose folder is missing can be removed by clicking it in the list.

The same project can be open in two windows. They take turns to save, so neither drops the other's reports. If one changes an attachment, the other says so before its next run, reloads the project and starts nothing until you try again. A run that was already going is not saved.

If VitaForge is closed by force during a job, its worker stops by itself. An emulator test first finishes an install, then closes Vita3K. If VitaForge cannot tell whether that install has ended, it leaves Vita3K open for you to close. Any temporary job folder left in `%TEMP%` is removed the next time VitaForge starts; one made by an older version is removed once it is a day old.

## Text commands

```sh
python vitaforge/forge.py source <folder>
python vitaforge/forge.py pe <file.exe-or-dll>
python vitaforge/forge.py vpk <file.vpk>
```

On Windows, use `py -3.13` instead of `python`. `forge.py build` is switched off, so start builds from the app. For the separate core translator, use the [core build guide](../v06/README.md).

## Convert images (command line, experimental)

A Vita has little memory for pictures, and most games ship far more than fits. This shrinks and compresses a game's images on the PC:

```sh
py -3.13 -m pip install --target vitaforge/deps -r vitaforge/requirements-images.txt
py -3.13 vitaforge/forge.py images <game's images folder> <new output folder>
```

It needs Python 3.12 or newer and two extra packages, Pillow and ispc_texcomp (Intel's texture compressor). On Linux, use your virtual environment's `python` instead of `py -3.13`. Windows and WSL each need their own copy. The game's folder is only read, and nothing is written to the output folder unless the whole run finishes. An image that cannot be read is listed in the report and the rest go on. Pictures above 67 million pixels (8192x8192) are refused.

**It does not make a game use the result.** The game's own image loading has to be changed to read the sheets, and nothing here has been seen on a Vita yet. The output holds the game's artwork, so its licence still applies: keep it out of this repository.

The output folder has:

- `sheets/*.dds` — the pictures, laid out on power-of-two sheets (the Vita uses that much memory whatever the size). `dxt1` is for images with nothing see-through, `dxt5` for the rest, and `rgba8` (uncompressed) for tiny images, which compression spoils most.
- `images.tsv` — where each picture is; see below.
- `report.txt` — memory before and after, and anything that needs attention. `report.json` adds settings, tool versions and file hashes.
- `preview.png` — the twelve images that lost most, before and after compression.

A **recipe** says how a game names its images and how to treat each folder: how much to shrink, whether images share sheets, and whether alpha is `straight` (most games) or `premultiplied`. `plain` (the default) keeps every image's size. `endless-sky` is for Endless Sky. To write your own, copy one from `vitaforge/textures/recipes/` and pass its path to `--recipe`.

`images.tsv` is UTF-8 text with tab-separated lines:

```
vitaforge-images  1  <alpha>
sheet  <number>  <file>  <width>  <height>  <format>
image  <name>  <frame>  <sheet>  <x>  <y>  <width>  <height>  <original width>  <original height>
```

For whoever changes the game's loading code:

- Draw at the original size and take texture coordinates from the sheet position, so shrinking does not change the layout.
- Each picture's outer pixels are repeated for one pixel around it, which is enough for smooth scaling. A shader that reads further out (blur, outlines) must stay inside the picture itself. There are no mipmaps.
- A picture's frames share a sheet unless `report.txt` says otherwise.
- Code that measures an image's pixels, such as collision outlines or fonts, still needs the original file or must read the compressed alpha.

## Run the tests

The test suite is offline and builds synthetic PE, source and VPK fixtures in temporary folders. It never launches a fixture or needs Vita3K or VPK build artifacts. `pefile` is required for the executable tests, and the image converter's tests are skipped without the packages in `requirements-images.txt`.

From the repository root, for example with a disposable virtual environment:

```sh
python3 -m venv /tmp/vitaforge-test-venv
/tmp/vitaforge-test-venv/bin/pip install -r vitaforge/requirements.txt
/tmp/vitaforge-test-venv/bin/python -m unittest discover -s vitaforge/tests -t . -v
```

On Windows:

```text
py -3.13 -m venv %TEMP%\vitaforge-test-venv
%TEMP%\vitaforge-test-venv\Scripts\pip install -r vitaforge\requirements.txt
%TEMP%\vitaforge-test-venv\Scripts\python -m unittest discover -s vitaforge\tests -t . -v
```

The portable check command runs the same offline regression suite without built VPKs:

```sh
python vitaforge/check.py
```

The Tkinter interface is presentation-only; backend behavior is covered by the offline suite. Perform a desktop smoke test after changing the UI: create a project, attach fixtures, run each inspection, reopen a snapshot and export all three report formats. Then build a package and test it in Vita3K.

## Report privacy

Reports and saved project history retain local paths, artifact names and source-derived findings. Build and emulator reports and logs can also contain local paths, including your user name in them, and text quoted from the game's source, the build and what the game printed. Review the complete export before sharing it. For public issues, prefer a synthetic fixture and share the minimum text needed to reproduce the finding. Earlier snapshots retain the fields they originally recorded.

The image converter's `report.txt` and `report.json` list the game's file names, and its `preview.png` shows the game's artwork. Check that you may share them before you do.

Open trusted local VitaForge projects and keep their folders under your control. The GUI runs inspection in a separate process with a deadline. It uses the current account's filesystem permissions. See the [security policy](../SECURITY.md) for what runs code and how to report a problem privately.

## Safety and provenance

- Inspection reads imported executables and archives as untrusted data and never executes them. Two actions run code, and both ask first: Build package runs a project's build scripts, and Test in emulator runs a VPK inside Vita3K.
- Local limits bound executable size, import counts, archive size/entry counts, metadata reads, manifests and reports (see `vitaforge/core/limits.py`).
- Unsafe archive paths, duplicate names, oversized entries and CRC errors become failed inspection snapshots or errors rather than being extracted.
- No dependencies are installed automatically.
- The source scanner, dependency knowledge and VPK/LiveArea validators are a pinned subset of <https://github.com/hammerill/ps-vita-porter> under the MIT licence; see `vendor/LICENSE` and `vendor/NOTICE`.
- PE parsing uses `pefile` (MIT). Capstone and pyelftools remain part of the separate v0.3/v0.4 recompiler pipeline and are not needed by the desktop app.

Development decisions and known limitations are recorded in [`DECISIONS.md`](DECISIONS.md).
