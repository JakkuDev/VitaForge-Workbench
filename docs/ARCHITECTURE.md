# VitaForge architecture

## Desktop workbench

The `vitaforge/` directory contains the Tkinter application. Inspecting, building and testing each run in a separate process, so the window stays usable and the work can be cancelled.

### Inspection

Inspection reads files and never runs them. Tk handles interaction, the inspection worker reads the attached artifact, and the parent stores a snapshot after a successful worker result. `.vitaforge/project.json` stores attachment paths and snapshot references. JSON, Markdown and text reports live under `.vitaforge/reports/`. The app validates size limits, persists failed inspection results and offers recovery for a complete snapshot interrupted before manifest registration.

Source inspection inventories a C/C++ project's build and dependency evidence. PE inspection uses pefile to read architecture, CLR metadata and static imports. VPK inspection validates the ZIP structure, entry limits and metadata using one open archive. Each report states the scope of the inspection.

Source inspection also looks for SDL2 code that builds for the Vita and then tends to fail when it runs. These checks search the text, so each finding names the code to look at.

### Build package

```mermaid
flowchart LR
    A[Game source folder] --> B{Has a Vita build?}
    B -- Yes --> D[Copy of the source]
    B -- No --> C[Draft saved in the project]
    C --> D
    D --> E[CMake and VitaSDK, in WSL on Windows]
    E --> F[VPK saved in the project]
    F --> G[Test in emulator]
```

After you confirm, `vitaforge/builder/` copies the source and builds the copy with your VitaSDK, through WSL on Windows. The project's own CMake scripts run without a sandbox.

If the source has no Vita build, VitaForge writes a draft `CMakeLists.txt` into the project, not into the game's folder. A draft has its own title ID and save folder. For SDL2 games it can add the code in `vitaforge/port_runtime/`, which scales the picture and turns buttons, sticks and touch into the keys, clicks and pointer the game reads. That code is reached by renaming the game's SDL calls during the build, so the game's files stay as they were.

Every draft also redirects the C and POSIX file calls, using the linker's `--wrap` option. A file the game writes next to itself goes to the draft's own folder on `ux0:`, and is read from there before the packaged copy. The draft sets the memory limit too, to 192 MB unless the user or the game chooses another, or the program is too large for that.

The draft also makes home screen pictures from the game's own icon, or a plain tile, using only Python's standard library. It can add TinyXML from `vitaforge/libraries/` and write a `config.h`. For games that draw with SDL's renderer, it waits for an older frame to be read before drawing over its memory. SDL 2.32.8's Vita renderer can otherwise overwrite it.

### Test in emulator

`vitaforge/emu/` installs a VPK in Vita3K on Windows, sends button presses to its window, takes screenshots and saves them with the log. This is the only part that starts a finished package. A result of "Stayed up" says that the program kept running, not that it plays correctly.

### The window

`vitaforge/ui/` draws the main window as one picture on a Tk canvas, with a text box for reports. This stops parts of a page appearing one after another on Windows. It uses Tk alone.

Two windows can have the same project open. They take turns to save, using a lock that the system releases if VitaForge stops.

### Ask an AI

`vitaforge/core/ask_ai.py` writes a question from chosen parts of a failed result and at most 40 log lines. It never opens the game's files. The user can copy the text and paste it where they like.

`vitaforge/ai/` is the only part that uses the network, and only from a button that says so. It has a small class for each service: ChatGPT, OpenAI, Claude and DeepSeek. Keys go in Windows Credential Manager, or in memory only on other systems.

### Try to fix it (experimental)

`vitaforge/ai/fixer.py` holds the conversation and `vitaforge/core/ai_changes.py` keeps the changes in the project's `ai-fixes/` folder, apart from the game. Each build puts them on top of its own copy of the source. The AI can write only C and C++ files inside the source. In a drafted build it can also name a library, a file to leave out or a simple setting, which VitaForge checks and turns into CMake itself. The number of builds, the number of questions and the highest expected cost are set before it starts. The checks on new code are a second fence, not a sandbox. What keeps the user's files safe is `vitaforge/builder/confine.py`: a build with an AI's changes runs under Linux's Landlock, so it can open only its copy of the game, VitaSDK and the system's tools.

### Image converter

`vitaforge/textures/` is a separate command-line tool. It shrinks a game's images, compresses them with ispc_texcomp and lays them out on power-of-two sheets with an index. It is not connected to Build package, and the game's own code must be changed to read the result.

## Recompiler prototype

```mermaid
flowchart LR
    A[Trusted probe source or assembly] --> B[i386 relocatable ELF object]
    B --> C[ELF validation and Capstone decode]
    C --> D[Generated C]
    D --> E[Native 32-bit and 64-bit suites]
    D --> F[VitaSDK ARM build]
    F --> G[Verified VPK]
    G --> H[Vita3K or physical Vita test]
```

`v06/translate.py` resolves local instruction targets and emits C using an emulated flat address space, integer registers and CPU flags. The caller supplies the probe inputs. Assembly fixtures compare arithmetic and flags against native x86 execution. Unsupported opcodes, widths and relocations end translation with diagnostics.

Guest memory is one 4 KiB block. Input values start at address 256 and the stack starts at 3840 and grows down towards them. Code that uses more than about 3.3 KB of stack can overwrite the inputs without a fault. See the Core's [known limits](../v06/README.md#known-limits).

The desktop and core have separate entry points and release gates. The Licar hybrid calls the generated C through the same scalar probe ABI. A game wrapper marshals values and checks the result. Each generated function has mutable guest memory and flags, so Licar calls it serially from the game thread. The rest of the game uses native C. See [the Licar demonstration](LICAR.md).

## Compatibility

| Input or target | Scope |
| --- | --- |
| C/C++ project | Read-only porting inventory with bounded source and asset reads. Build package can then try a Vita build, using a draft for simple SDL2 games that have none |
| Windows EXE or DLL | Static PE metadata/imports; runtime behavior and dynamic imports require separate evidence |
| i386 ELF object | Limited probe ABI and explicitly implemented instruction forms; relocations affecting code are rejected |
| PS Vita VPK | Structural and metadata checks on desktop. Test in emulator can run it in Vita3K; a physical Vita needs a separate test |
| Licar | Five verified gameplay routines through the i386-to-C probe ABI, with most of physics and the frontend compiled from native source |
