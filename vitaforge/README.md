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

Run VitaForge as an ordinary user. Use only project folders you control.

1. Install Python 3.13 from [python.org](https://www.python.org/downloads/). Keep the Python launcher (`py`) and Tcl/Tk options on.
2. [Download VitaForge v0.8.1-preview (ZIP)](https://github.com/JakkuDev/VitaForge-Workbench/archive/refs/tags/v0.8.1-preview.zip). In Downloads, right-click the ZIP. Choose **Extract All** and then **Extract**.
3. Open the extracted folder, `VitaForge-Workbench-0.8.1-preview`. If all you see inside is another folder with the same name, open that too. Stop when you see `README.md`, `SECURITY.md` and the `vitaforge` folder together. Right-click an empty space and choose **Open in Terminal**. Paste this line into the window and press Enter:

   ```text
   py -3.13 -m pip install --target vitaforge/deps -r vitaforge/requirements.txt
   ```

   This installs `pefile`, the one package the workbench needs, inside the VitaForge folder.
4. When the command finishes, return to File Explorer. Open `vitaforge` and double-click `VitaForge.cmd`. A console window stays open behind the app and shows any errors.

### Check your first game

You can check files on Windows before you install Ubuntu. If you use Linux, [start the app first](#set-up-on-linux), then come back.

1. Choose **New project**. Type a name. Choose where to create the project folder. Later, choose it from the list or use **Open project**.
2. In **Tools**, look under **Files**. Pick one option.
   - **Source folder** → **Choose folder** for the game's C or C++ source code.
   - **Windows program** → **Choose .exe or .dll** to check a Windows file. You need source code to build a Vita package.
   - **Vita package** → **Choose .vpk** if you already have a package.
3. Choose **Check files**. If you added several items, choose which one to check. The check reads the files without running them. It can take up to two minutes. **Cancel check** stops it without saving a result.
4. Read the report in **Results**. Earlier results appear beside the latest one. Before you share a report, check it for names, paths and private text. **Save report** saves a copy as text, Markdown or JSON.

The four tools at the top are always shown. One that you can't use yet says what it needs, and the suggested next step is highlighted.

Even if the check finds no problems, the game could still be unsafe or fail to run. You can stop here. To build from source on Windows, go to [step 2](#2-add-building-optional). If you have a VPK on Windows, skip to [emulator setup](#3-add-emulator-testing-optional).

### 2. Add building (optional)

Skip this if you already have a VPK. WSL lets you run Linux tools inside Windows. Ubuntu is the version of Linux used here.

1. Install WSL with Ubuntu by following [Microsoft's guide](https://learn.microsoft.com/en-us/windows/wsl/install). Do the remaining steps in Ubuntu.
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
2. Put it in `C:\Vita3K`, or use **Choose Vita3K…** in the test window later to find `Vita3K.exe`.
3. Close Vita3K before you start a test.

## Build or test your game

### Build from source

If you already have a VPK, skip to [Test a VPK on Windows](#test-a-vpk-on-windows).

> **Before you build**, back up important files. VitaForge builds a copy. The game's own build scripts can still change files you can edit, including the original source. In WSL this usually includes your Windows files. Only build source you wrote or trust. A game's build scripts can also download or install software.

With the source folder attached, open **Tools** and choose **Build package**. Read the warning before you press **Build**. If it works, look in the project's `packages/` folder for the `.vpk`.

### Test a VPK on Windows

> **Close Vita3K and back up any saves you care about before testing.** Only test packages you made or trust. This runs the game on your PC. The game can change your saves. Testing replaces any copy with the same title ID, the code Vita3K uses to identify the game.

With a VPK attached, choose **Test in emulator** in **Tools**. Read the warning. The title ID tells you which game the test could replace. VitaForge may be unable to tell if it is installed. If you need to keep that copy, press **Cancel**. Choose **Run test** to continue. Let Vita3K finish installing before you close it. [Read what to do if it stalls](#test-in-emulator-windows).

The result and its screenshots appear in **Results**. **The game stayed up** means it kept running until the test ended. It does not mean that the game plays correctly.

If a build or test fails, read **Results**. Before sharing anything, check for private details in errors and logs. Open the **AI chat** tab to ask about the game. If you have no AI connected, type a question. Check the extra text before using **Copy question**. Read it again before sharing it.

## Set up on Linux

[Download the preview ZIP](https://github.com/JakkuDev/VitaForge-Workbench/archive/refs/tags/v0.8.1-preview.zip) and extract it. Open a terminal in the folder that contains both `SECURITY.md` and the `vitaforge` folder.

Use Python 3.12 or newer with Tk installed. The emulator test is Windows only.

```sh
python3 -m venv .venv
.venv/bin/pip install -r vitaforge/requirements.txt
.venv/bin/python vitaforge/forge.py
```

Builds run directly on Linux, with the same tools as step 2 above. macOS should be able to check files in the same way, but it has not been tested.

After launch, [check your first game](#check-your-first-game).

## Build package

With a source folder attached, **Build package** asks you to confirm. VitaForge builds a copy. The game's own build scripts can still change files you can edit, including the original source. In WSL this usually includes your Windows files. Only build source you wrote or trust. Back up important files first. If the build succeeds, VitaForge saves the VPK in the project's `packages/` folder and tries to attach it for testing.

- A folder with its own Vita build (porter's `vita.toml`, or a `CMakeLists.txt` that creates a VPK) is built as it is. A CMake build in a subfolder counts too; if several folders have one, the build stops and a `vita.toml` with `[project] source_dir` chooses. Otherwise VitaForge writes a **draft** to `vita-port/<source>/CMakeLists.txt` in the VitaForge project and builds that. Each source folder has its own draft (a moved folder gets a new one), with its own title ID (starting `VFD`) and its own `ux0:data` folder. Folder settings recognised as used for saving or configuration point there, and VitaForge also redirects many settings that name a Vita path (`ux0:` and the other drives). A path that contains `..` can still reach another game's files. Back up your saves before testing. See [Test in emulator](#test-in-emulator-windows). If the game only reads from such a path, copy the files into the draft's folder, or put the old path back in the draft's `CMakeLists.txt`. Other folders the package provides (pictures, levels) point into the package, and anything unclear is listed in the draft notes. Vita paths written in the game's own code are listed with their files but not changed, so they can still reach real files. A draft saved earlier is built as it is, with a warning if it names a path outside its own folder. Edit it as the port progresses: VitaForge reuses your saved draft. The game's build scripts still run. Vita Makefiles are reported but cannot be run.
- The draft takes the C/C++ sources (leaving out tests and other platforms), headers, libraries the scanner recognises, settings from `configure.ac` and makefiles, and data folders. Game files the source does not include go in `vita-port/<source>/add-data/` and are packaged as `data/`. It suits single-program SDL2 games. It uses a copy of the code and does not set up OpenGL, so a draft that builds may still not run properly.
- A draft fills in what a game written for a PC often lacks:
  - **Home screen pictures**, made at each build from the game's own icon and title picture (PNG, BMP or ICO, found by name), or a plain tile with its first letter. To use your own, put `icon.png` (square) or `background.png` (wide) in `vita-port/<source>/home-screen/` and build again. A finished `sce_sys/` folder there is used as it is, except pictures a Vita would refuse.
  - **Header names** written with other capitals than the real file (`sdl.h` for `SDL.h`), and standard C++ headers that older compilers did not insist on.
  - **TinyXML**, if the game needs it and the download leaves it out (`libraries/`). Another missing library is named in the build report, with where to put it.
  - **`config.h`**, for a game whose `configure` script would write one: from what the code asks about and what VitaSDK has. The script itself is not run.
  - **Data folders by the name the game uses.** `gfx/` is packaged as `data/gfx/` and `assets/` as `data/`, and both names work.
  - **A start option.** A game that accepts `windowed` is started with it, since only a window can be scaled. `arguments =` in `settings.txt` changes this.
  - **A home folder**, `home/` in the draft's `ux0:data` folder, for Linux games that save under `HOME`.
- Every draft adds code for saves and memory to the build copy:
  - A file the game writes next to itself (a relative path or `app0:`, which is read-only on a Vita) goes to `saved/` in the draft's own `ux0:data` folder, and is read from there before the packaged one. This covers the C and POSIX file calls, so also C++ streams and SDL's file calls, and creating folders, deleting and renaming. A deleted or renamed packaged file is noted in `removed/`; a delete or rename fails if the note cannot be written, and renaming a folder that the package holds is refused. A save replaced by renaming a new file over it is set aside as `name#vfd-old` until the new one is in place, and put back at the next run if the game stopped in between. SDL's preference folder is `pref/` in the same folder. Full paths such as `ux0:` written in the game's code, the Vita's own `sce` file calls, `mkstemp` and `tmpfile` are not redirected.
  - The game may use 192 MB of memory (newlib gives 128 MB unasked; a Vita app has about 256 MB in all). `memory =` in `vita-port/<source>/vitaforge-draft/settings.txt` changes it, from 16 to 224. If the program itself is too large for that, the game gets less and the report says so. A game that sets `_newlib_heap_size_user` itself keeps its own value. Not measured on a physical Vita.
  - VitaForge's own messages go to `vitaforge-log.txt` in the draft's folder, not the shared `ux0:data/SDL_Log.txt`. The game's own `SDL_Log` calls are not changed.
- For SDL2 games the draft can also add optional helps, set in the same `settings.txt`. Change a line and build again.
  - `screen = fit` scales a window that is not 960x544 to fill the screen without stretching. A game that already fills the screen is left alone, and so is one that draws with SDL's software renderer, a window surface or its own OpenGL. A game that asks for true fullscreen (`SDL_WINDOW_FULLSCREEN`) at another size is given a 960x544 window by SDL, so it is not scaled.
  - `controls = keys` gives the buttons and sticks the jobs listed below it in the file: typing a key, a left, right or middle click, the mouse wheel, or moving a pointer that is drawn over the game. The draft starts with the layout that suits the game's code: a **keyboard game** (D-pad and left stick: arrows, or W, A, S and D if those are what it reads; Cross: Space; Circle: Escape; Start: Return), a **mouse game** (sticks and D-pad: pointer; Cross, Circle and Square: left, right and middle click; L and R: wheel; Select: Escape), or both (keyboard, with the right stick as the pointer, R as left click and L as right click). A button whose usual key the game never reads gets another common action key that it does read, if there is one. The guess can be wrong; **Change controls** in the Build package window changes any of it once a draft exists. It is off for games with SDL GameController support, which already know the Vita's buttons, and for games that read neither keys nor clicks. It switches off a game's plain joystick code, which expects a PC controller's layout. The pointer is not drawn if the game hides its cursor (it usually draws its own), and there is no pointer for games that do not draw with SDL's renderer. Mouse look, as in a 3D shooter, and typing text (such as a name entry screen) are not provided.
  - `touch = click` makes a touch a left click, as SDL does on phones but not on the Vita.

  The helps are in `vitaforge-draft/`, copied into the draft, and reach the game by renaming its SDL calls at build time; VitaForge adds them to the build copy. A draft written before this does not have these (or saves and memory), or has an older copy: delete its `CMakeLists.txt` (after saving any edits) and build again. That replaces the added `.c` and `.h` files, including changes made to them, and keeps `settings.txt`; add a `memory =` line to an older one to change the memory.
- For games that draw with SDL's renderer, frames are kept apart. SDL's Vita renderer can overwrite a frame that is still being drawn, which shows as a mixed-up picture for a moment. A draft waits until the older frame has been read. It has no setting, and works with scaling on or off.
- On Windows the build runs in your default WSL distribution, or in the one holding the source or project if that is a `\\wsl.localhost` path (two different ones are refused). That distribution needs `python3` (3.12 or newer), CMake, `pkg-config` and VitaSDK in `~/vitasdk` or `/usr/local/vitasdk` (or wherever `VITASDK` points, but a value set only in your shell's start-up file is not seen when VitaForge starts the build from Windows). VitaForge itself installs nothing. The game's own scripts can download or install software. On Linux it runs directly.
- The build itself is porter's `vita build` (bounded parallel jobs, timeouts, error summary). The report keeps the errors, `vita-build.log`, tool versions and hashes.
- **Cancel build** stops the compiler, including inside WSL.
- The temporary folder's name is kept out of the program, so identical source gives an identical `eboot.bin`. The VPK's own hash still differs between builds because the archive records times.

## Test in emulator (Windows)

> **Back up your Vita3K saves before you start.** Only run packages you built or trust. The game runs on your PC and may change its saves. Installing it replaces any copy with the same title ID. Closing Vita3K during installation can leave the game incomplete.

With a VPK attached, choose **Test in emulator**. Read the warning before you press **Run test**. Vita3K installs and starts the game. VitaForge follows a short list of steps (wait, screenshot, press or hold a button), then closes Vita3K.

- Close Vita3K before the test. VitaForge looks for `C:\Vita3K\Vita3K.exe`, or use **Choose Vita3K…** in the test window (`VITAFORGE_VITA3K` also works).
- Buttons follow your Vita3K keyboard bindings and are sent only to the game window. Leave that window unminimised so it can be captured.
- **Cancel test** saves nothing. An install in progress is finished first (see below for one that stops moving), because Vita3K deletes the old copy before unpacking the new one; then Vita3K is closed. A timeout and closing VitaForge do the same.
- The three-minute wait for the game window starts when the install finishes. Time the PC spends asleep is not counted by any of the test's waits.
- An install Vita3K reports as failed is ended. One that shows no sign of life for five minutes (nothing logged and next to nothing read or written) is given up, and Vita3K forced to close; the installed copy may then be incomplete.
- If Vita3K stays busy but for five minutes starts no new file and grows none, VitaForge cannot tell whether it is still installing. It asks you whether to keep waiting or close Vita3K, also after Cancel, and asks again five minutes after "Keep waiting".
- The test window says when the package's title ID is already installed. A game with a fixed save path in its own code can still reach real saves.
- The result is **Stayed up**, **Stopped** or **Did not start**, with screenshots, `vita3k.log`, the emulator version and the package hash. "Stayed up" does not mean the game looks, sounds or plays correctly, and says nothing about a physical Vita.

## Ask an AI

Every project has an **AI chat** page, beside **Tools** and **Results**. Ask anything about the game or its latest result, and reply as in any chat. **Ask an AI** in a result opens the chat with that result. Review the question and any details from the game before you share them. If you have not connected an AI, **Copy question** copies your question for any AI you use.

![The AI chat: a question about a failed build, and an example answer](docs/images/ai-chat.png)

- **Before you copy or send a question**, check the line above the box. It names the result or game details VitaForge will add. Choose **See what is sent** to review, change or delete the extra text. Press **Use this** to keep your edits. **Leave it out** skips the extra text until you press **Add it**. Earlier messages may still include those details. Check them before changing services. VitaForge may attach an old result again if it falls outside the recent chat.
- If you connected an AI, check the service name below the box. With an API key, check the estimate too. The actual charge can be higher. **Send** or Enter sends your message and the recent chat to the service shown.
- A failed build or test adds the error, a few details of the tools, at most 40 lines of the log and what to check first. Those lines can quote single lines of the game's code or messages, and can hold private details. Chat does not open the game's files.
- VitaForge tries to hide your user name, PC name, full paths, email addresses and secrets like `password=...` in the result. It can miss details such as a name the game prints. It sends what you type as written. Keep passwords and keys out of the chat.
- Text from the game and its tools is put between two marker lines, and the AI is told to treat it as information and not follow instructions in it. That lowers the risk but cannot rule it out, so check a suggestion before you use it.
- Each project has one active chat. **Clear chat** starts a new chat and keeps the old one on disk. **Chat log** shows the saved conversations. Opening it sends nothing. **Try to fix it** can include the last answer about that build even after you clear the chat.
- Each question includes earlier chat messages. Once the chat exceeds 40,000 characters, VitaForge sends only the latest part to limit the cost. A line shows where that part starts.

### Connect your own AI

**This is experimental,** optional and off until you connect one. Choose **Connect your own AI** at the bottom left:

| AI | What you need | What a question costs |
| --- | --- | --- |
| ChatGPT | A Plus or Pro plan: **Continue with ChatGPT** opens your browser to sign in | Nothing extra; it counts towards your plan |
| OpenAI | An API key with credit, paid for separately from ChatGPT | Usually a few cents |
| Claude | An API key with credit from the Claude Console. Anthropic does not let other apps use a Claude plan such as Pro or Max | Usually a few cents |
| DeepSeek | An API key with credit | Usually less than 1 cent |

If you have no AI connected, use **Copy question**. Check the copied text before pasting it into another service, even a free one. You can connect several and switch with **Use another AI**.

**Chat tests.** ChatGPT and DeepSeek have both answered in VitaForge's AI chat. ChatGPT used the browser sign-in. OpenAI API keys and Claude have only been tried with simulated replies.

- **Connect**, **Continue with ChatGPT** and **Sign out** can contact the service. With a ChatGPT plan, VitaForge may renew your sign-in first. In chat, **Send** or Enter sends one request to the service shown. VitaForge does not send a failed request to a different service. **Stop** ends the wait, but the service may still charge for work it had done. Earlier messages can go to a new provider if you switch and send again. During a fix, **Start with …** and **Keep trying** can each send several requests and start builds. VitaForge can send a new error without another click.
- With an API key, VitaForge estimates the cost from the chat length and the reply limit. If the service reports how much text it processed, VitaForge uses that to calculate the cost after the reply. It uses prices from the date shown. Check the provider's current prices. **The price is an estimate.** Text with many symbols or Chinese characters can cost more than shown. Set a spending limit with your AI provider too.
- **ChatGPT sign-in** saves your email address, account ID and a token that renews your sign-in. It also keeps IDs for this app. These details identify you and let VitaForge send questions directly to OpenAI. Only OpenAI receives the sign-in details. VitaForge has no server of its own. Review the sign-in notice before you continue.
- For a ChatGPT plan, you can see and limit what VitaForge uses in ChatGPT's settings: **Manage usage** opens them.
- Each message is sent with everything said before it in the chat, or the latest part of a long chat, to the AI the page names.
- On Windows, VitaForge stores each key or sign-in in Credential Manager under a name starting `VitaForge:`, encrypted for your Windows account. Other programs running as you could still read it. Elsewhere it is forgotten when VitaForge closes. VitaForge stores these credentials separately from projects, reports and logs. VitaForge refuses to send a message that contains the key of the service you are using. Any other key or password that you paste into a message, or leave in code, can be sent and saved. **Remove key** removes the stored key. **Sign out** clears the saved email and sign-in token. VitaForge keeps your ChatGPT account ID and app IDs so OpenAI recognises this copy next time.
- Answers here are advice only. VitaForge changes nothing because of one, unless you choose **Try to fix it**.
- Each provider's terms and privacy policy cover what you send. DeepSeek is based in China. Anthropic keeps questions to the Claude model used here for at least 30 days.

### Let an AI try to fix a build

**Automatic build fixes are experimental. Only DeepSeek has been tried for this step.** After a build that failed in the game's code, **Try to fix it** opens a window where you can review the first message. You find the button in **Results**, and above an AI chat about that build. It suits small problems, such as a missing file, a Windows-only call or a library that was not linked. A game that needs its graphics or a large library replaced is too much for it.

> **Before you start**, back up important files. Use only source you wrote or trust. The first message can include code near a build error. It can also include an answer from a cleared chat. Later messages can include more code. VitaForge sends these lines as written, including any names, passwords or keys in them. Only share code you have permission to send.
>
> Text in the game can mislead the AI. VitaForge builds changes without waiting for you to review them. The game's scripts can run code on your PC. A helper program could damage your files even with Linux file limits.
>
> With an API key, check the estimate before starting or choosing **Keep trying**. **The price is an estimate.** The provider may charge more. Set a spending limit with the provider too.

1. Read the first message. Pick 1, 3 or 5 tries. Press **Start with …** only if you agree to send that message and let VitaForge build the changes automatically.
2. The AI can ask for more code. VitaForge shows the changes and starts the build without waiting for another click. If the build fails, it can send the next error and code around it.
3. It stops on success, when the AI gives up or when you press **Stop**. It also limits tries and questions (two per try plus one). With a key, it stops if it expects the next question to take this round over budget. **Keep trying** allows another round with the same number of tries. Check the estimate again before you agree.

- VitaForge saves edits in the project's `ai-fixes/` folder. Later builds apply them to a copy of the source. **See AI changes**, in **Tools**, shows them all, and **Undo all changes** deletes them. A package that was already built stays. Undo cannot reverse damage from a build script.
- **See everything sent** shows the conversation, with characters you could not otherwise see as marks such as `[U+202E]`. VitaForge tries to save a copy in `.vitaforge/ai-fixes/<inspection-id>.txt`. It tries to hide private details in the error and log. It can miss some. It does not hide secrets in source code.
- The AI can add or edit C and C++ files in the game. VitaForge blocks direct edits to scripts and build files. These files can run commands on your PC. In a drafted build it can also ask for a library, a source file to be left out, or a simple setting; VitaForge checks these and writes them itself. VitaForge also refuses new code that plainly includes files from outside the game, adds assembly code or names Vita paths such as `ux0:`. These checks can be bypassed. Do not rely on them to protect your files.
- Linux uses Landlock to limit which files a build with AI changes can open. If VitaForge cannot set those limits, it stops the build. The build can read its temporary copy, VitaSDK, VitaForge and system tools. Linux can refuse other file requests. If VitaForge detects a blocked path in a failed build log, it stops the fix. It keeps that result out of the next message.
- **A helper program can still damage files.** The file limits do not cover the network, programs already running (such as Docker or an SSH agent) or the finished game. The game's own build scripts can run helper programs the AI edited. A helper could change file permissions. On older Linux kernels it could also empty a file. Only use source you wrote or trust.
- **VitaForge does not wait for anyone to review the code before it builds it.** VitaForge filters some edits but cannot tell what the code does. Only use this on source you trust. A successful build does not start the game. Read the changes and the AI's reasons before testing. Check whether it left anything out. On Windows, back up your saves before choosing **Test in emulator**. Testing runs the package and replaces any installed copy with the same title ID. The game can change your saves. It starts only when you confirm.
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

- Inspection reads imported executables and archives as untrusted data and never executes them. **Build package** runs build scripts. **Test in emulator** runs the game in Vita3K. Both ask first. Starting an AI fix also allows automatic builds. Read the [limits on AI builds](../SECURITY.md#your-own-ai-experimental) first.
- Local limits bound executable size, import counts, archive size/entry counts, metadata reads, manifests and reports (see `vitaforge/core/limits.py`).
- Unsafe archive paths, duplicate names, oversized entries and CRC errors become failed inspection snapshots or errors rather than being extracted.
- No dependencies are installed automatically.
- The source scanner, dependency knowledge and VPK/LiveArea validators are a pinned subset of <https://github.com/hammerill/ps-vita-porter> under the MIT licence; see `vendor/LICENSE` and `vendor/NOTICE`.
- PE parsing uses `pefile` (MIT). Capstone and pyelftools remain part of the separate v0.3/v0.4 recompiler pipeline and are not needed by the desktop app.

Development decisions and known limitations are recorded in [`DECISIONS.md`](DECISIONS.md).
