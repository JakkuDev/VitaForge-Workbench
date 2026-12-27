# Security and report privacy

Use the [private vulnerability reporting form](https://github.com/JakkuDev/VitaForge-Workbench/security/advisories/new) for security findings. Include the affected version and a minimal synthetic case. Keep credentials, private file paths, signed URLs and personal information out of issue text, attachments and screenshots.

## What runs code and what doesn't

| Action | What it does | Runs code from the game? |
|---|---|---|
| **Check files** | Reads source folders, Windows executables and VPK packages as data | No |
| **Build package** | Copies the source folder and builds the copy with your VitaSDK, in WSL on Windows | **Yes.** It runs the project's own build scripts |
| **Test in emulator** | Installs a VPK in Vita3K on Windows, starts it and presses buttons | **Yes.** The game runs inside Vita3K |
| **AI chat** | Can add a result to your question. Each new message can include earlier messages. You can copy it, or send it to an AI you have connected | No. It sends only when you press **Send** or Enter |
| **Try to fix it** (experimental) | Sends parts of the game's code to the AI you connected, puts its changes on a copy, and builds that copy | **Yes.** It builds code that the AI wrote |
| **`forge.py images`** | Reads a folder of images and writes compressed copies to a new folder | No, but it opens the images with the Pillow library |

VitaForge asks before you start a build, an AI fix or a test. **An ordinary build or emulator test can affect your PC.** Do not rely on either one to protect your files. Linux uses Landlock to limit which files a build with AI changes can open. If VitaForge cannot set those limits, it stops the build. Once you start a fix, VitaForge can rebuild automatically. See the limits below. Only build source and test packages that you made or trust. Back up important files first.

### Build package

- Build scripts have the same access as your Linux user. In WSL that normally includes your Windows files.
- VitaForge builds a temporary copy. The game's own build scripts can still change files you can edit, including the original source. Back up important files before you build.
- VitaForge downloads and installs nothing. A project's build scripts might.

### Test in emulator

- Installing a package replaces any copy with the same title ID in Vita3K. The test window warns you if it finds one, or says that it could not check.
- Vita3K deletes the old copy before it unpacks the new one. If Vita3K is closed during an install, the installed game can be left incomplete.
- If VitaForge is closed by force during a test, an install is finished first and then Vita3K is closed. If VitaForge can't tell whether the install has ended, it leaves Vita3K open for you to close.
- The game can change its saves. Back up any saves you care about first.
- Drafted builds get their own title ID and save folder. A path written into the game's own code is listed in the draft notes but not changed, so it can still reach a real game's files. So can a build setting with a path that contains `..`.

### Your own AI (experimental)

You can copy a question without connecting an AI. You need to connect an AI to send it from VitaForge or start a fix. ChatGPT and DeepSeek have both answered in VitaForge's AI chat. Chat with an OpenAI API key and chat with Claude have only been tested with stand-ins. Only DeepSeek has been tried for automatic build fixes.

- **VitaForge builds the AI's changes without waiting for a review.** The AI can only edit or add C and C++ files inside the game. VitaForge refuses direct edits to build files, scripts and paths outside the game. VitaForge checks and writes a few build settings itself. Code checks can be bypassed. Read the changes before you run the game.
- Landlock is a Linux feature that limits which files a program can open. VitaForge requires it for builds with AI edits. The rules allow access to the temporary copy, VitaSDK, VitaForge and system tools. They do not restrict network access. They do not control programs already running, such as Docker or an SSH agent. They do not apply to the finished game.
- **An AI's change can run on your PC during a build.** A game with its own Vita build can compile and run helper programs changed by the AI. A helper could change file permissions. On older Linux kernels it could also empty a file. A successful build does not start the game. You confirm the emulator test separately.
- **A game's own text can try to steer the AI.** VitaForge marks that text as information, which lowers the risk but doesn't remove it. Read the changes before you test the game.
- VitaForge stores the edits in the project's `ai-fixes/` folder. It adds them to a fresh copy when you build. **Undo all changes** removes those edits. It leaves existing packages in place. It cannot undo what a script has done to other files.
- Before you press **Start with …**, read the first message. It can include code near a build error and advice from an earlier chat. Later messages can include more code. VitaForge sends these lines as written, including any names, passwords or keys in them. Only use code you have permission to share. Use **See everything sent** to review the conversation.
- On Windows, keys and sign-ins are kept in Credential Manager, encrypted for your Windows account. Other programs running as you can still read them. On other systems they are forgotten when VitaForge closes.
- VitaForge sends the stored API key to its provider over HTTPS. It refuses redirects. VitaForge keeps the stored key out of project files, reports and logs. It refuses to send a message that contains the key of the service you are using. Any other key or password that you type, or that is in the code, can be sent and saved.
- With an API key, check the cost before sending a question, starting a fix or choosing **Keep trying**. **The price is an estimate.** Text with many symbols or Chinese characters can cost more than shown. Set a spending limit with your AI provider too.

### Checking files

The VPK validator reads the archive and stages only named metadata files in a temporary directory. The app enforces an inspection deadline and file-size limits. Version 0.6.1-rc2 had gaps in these checks, listed in the [release notes](docs/RELEASE-0.7.0-PREVIEW.md#fixed), so use the newest version to inspect files you did not make. The worker has your account's access to files. Remote or changing paths, modified project files and symlinks can affect which files are read.

Run VitaForge as an ordinary user, not as an administrator, and open only project folders under your control.

## Report privacy

Review every report, log and screenshot before sharing it.

- **Check reports** can include full paths, file names, import names and findings from the source.
- **Build and emulator reports and logs** can also include your Windows and Linux user names, as part of a path, and text quoted from the game's source, the build and what the game printed.
- **AI chat** tries to hide your user name, PC name, full paths, email addresses and passwords in the information it adds. It can miss private details. It sends your own text as written. Review the text before copying or sending it. A log can include lines of code. **Leave it out** skips the attachment. Earlier messages can still go with your question.
- VitaForge saves chats and records of AI fixes under `.vitaforge/` in the project. They can contain your questions, the AI's replies and game code. **Clear chat** keeps the old conversation in **Chat log**. Check these files before sharing the project. Never put a password or key in chat.
- **Emulator tests** save screenshots of the game.
- **Image converter reports** list the game's file names, and `preview.png` shows its artwork.

Markdown exports show text taken from a game as plain text, not as active links or images. One exception is known: some viewers turn an email address in that text into a link. Reports saved by earlier versions keep what they recorded. Don't open those in a viewer that loads remote links or images until you have checked them.

## Core translator

The experimental Core accepts trusted, locally built i386 ELF probe objects. Generated code and the standalone translation scripts run without a guest execution budget. Inspect inputs, and use process limits if you experiment with probes. Some faults are not detected: a deep stack can change the input values and still report success. See the Core's [known limits](v06/README.md#known-limits).
