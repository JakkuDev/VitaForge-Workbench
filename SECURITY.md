# Security and report privacy

Use the [private vulnerability reporting form](https://github.com/JakkuDev/VitaForge-Workbench/security/advisories/new) for security findings. Include the affected version and a minimal synthetic case. Keep credentials, private file paths, signed URLs and personal information out of issue text, attachments and screenshots.

## What runs code and what doesn't

| Action | What it does | Runs code from the game? |
|---|---|---|
| **Check files** | Reads source folders, Windows executables and VPK packages as data | No |
| **Build package** | Copies the source folder and builds the copy with your VitaSDK, in WSL on Windows | **Yes.** It runs the project's own build scripts |
| **Test in emulator** | Installs a VPK in Vita3K on Windows, starts it and presses buttons | **Yes.** The game runs inside Vita3K |
| **AI chat** | Puts your question, with the latest result, in a chat. You can copy it, or send it to an AI you have connected | No. It sends only when you press **Send** or Enter |
| **Try to fix it** (experimental) | Sends parts of the game's code to the AI you connected, puts its changes on a copy, and builds that copy | **Yes.** It builds code that the AI wrote |
| **`forge.py images`** | Reads a folder of images and writes compressed copies to a new folder | No, but it opens the images with the Pillow library |

VitaForge asks you to confirm before it builds or tests. **There is no sandbox**, except that a build with an AI's changes can't open your own files (see below). Only build source and test packages that you made or trust.

### Build package

- Build scripts have the same access as your Linux user. In WSL that normally includes your Windows files.
- The original source folder is not written to by VitaForge, but a build script could write anywhere your user can.
- VitaForge downloads and installs nothing. A project's build scripts might.

### Test in emulator

- Installing a package replaces any copy with the same title ID in Vita3K. The test window warns you if one is installed.
- Vita3K deletes the old copy before it unpacks the new one. If Vita3K is closed during an install, the installed game can be left incomplete.
- If VitaForge is closed by force during a test, an install is finished first and then Vita3K is closed. If VitaForge can't tell whether the install has ended, it leaves Vita3K open for you to close.
- The game can change its saves. Back up any saves you care about first.
- Drafted builds get their own title ID and save folder. A path written into the game's own code is listed in the draft notes but not changed, so it can still reach a real game's files. So can a build setting that contains `..` or a list of folders.

### Your own AI (experimental)

Nothing here happens until you connect an AI. Only DeepSeek has given real answers in VitaForge so far.

- **Nobody checks the AI's code before it is built and run.** VitaForge accepts only C and C++ files inside the game's source, and a few build settings that it checks and writes itself. It refuses build files, scripts and paths outside the game. The checks on what new code contains can be got round, so what protects your files is that a build with an AI's changes can't open them: Linux refuses (its Landlock feature), and where it can't, VitaForge won't run the build. That does not limit the network, programs already running (such as Docker or an SSH agent), or what the finished game does.
- **An AI's change can run on your PC.** If a game has its own Vita build, that build may compile helper programs and run them; they can't open your files, but can change their permissions, or empty one on older Linux kernels. Otherwise the code runs only in Vita3K, when you start a test.
- **A game's own text can try to steer the AI.** VitaForge marks that text as information, which lowers the risk but doesn't remove it. Read the changes before you test the game.
- The game's folder is never written to. The changes are kept in the project's `ai-fixes/` folder, and **Undo all changes** deletes them.
- **Try to fix it** sends the game's code as it is written, including any password or name inside it. **See everything sent** shows all of it.
- On Windows, keys and sign-ins are kept in Credential Manager, encrypted for your Windows account. Other programs running as you can still read them. On other systems they are forgotten when VitaForge closes.
- A key is sent only to the company it belongs to, over HTTPS, and redirects are refused. It is not written to projects, reports or logs.
- With an API key, the highest expected cost is shown before you start. It is an estimate: text with many symbols or Chinese characters can cost a little more. Set a spending limit with the AI company too.

### Checking files

The VPK validator reads the archive and stages only named metadata files in a temporary directory. The app enforces an inspection deadline and file-size limits. Version 0.6.1-rc2 had gaps in these checks, listed in the [release notes](docs/RELEASE-0.7.0-PREVIEW.md#fixed), so use the newest version to inspect files you did not make. The worker has your account's access to files. Remote or changing paths, modified project files and symlinks can affect which files are read.

Run VitaForge as an ordinary user, not as an administrator, and open only project folders under your control.

## Report privacy

Review every report, log and screenshot before sharing it.

- **Check reports** can include full paths, file names, import names and findings from the source.
- **Build and emulator reports and logs** can also include your Windows and Linux user names, as part of a path, and text quoted from the game's source, the build and what the game printed.
- **The AI chat** takes out what it recognises as private, such as your user name, PC name, full folder paths, email addresses and passwords. It can miss some, so read the text before you copy or send it. Nothing is taken out of a reply you type, or of code that **Try to fix it** sends.
- **Your AI's answers**, and everything sent while it fixes a build, are kept in the project's `.vitaforge/` folder. They can include the game's code.
- **Emulator tests** save screenshots of the game.
- **Image converter reports** list the game's file names, and `preview.png` shows its artwork.

Markdown exports show text taken from a game as plain text, not as active links or images. One exception is known: some viewers turn an email address in that text into a link. Reports saved by earlier versions keep what they recorded. Don't open those in a viewer that loads remote links or images until you have checked them.

## Core translator

The experimental Core accepts trusted, locally built i386 ELF probe objects. Generated code and the standalone translation scripts run without a guest execution budget. Inspect inputs, and use process limits if you experiment with probes. Some faults are not detected: a deep stack can change the input values and still report success. See the Core's [known limits](v06/README.md#known-limits).
