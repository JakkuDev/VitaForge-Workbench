<div align="center">

<img src="assets/banner.png" alt="VitaForge PS Vita porting workbench banner" width="900">

# VitaForge

**Forging a new future for PS Vita game porting.**

![Version](https://img.shields.io/badge/version-0.7.1--preview-purple)
![Status](https://img.shields.io/badge/status-experimental-orange)
![Platform](https://img.shields.io/badge/platform-PS%20Vita-blue)
![Development](https://img.shields.io/badge/development-active-brightgreen)

An experimental game-porting toolkit, static recompiler and development workbench for the PlayStation Vita.

</div>

---

## About VitaForge

<img src="assets/logo.png" alt="VitaForge logo" width="220" align="right">

VitaForge is a desktop workbench for trying to bring games to the PS Vita, plus a separate static translation testbed. The workbench checks a game's source code, can draft and run a Vita build of it, and can test the finished package in the Vita3K emulator. The translator turns a small, supported part of i386 machine code into C.

**This is a preview.** Many games will not build or run without changes to their code, and nothing in it has been tested on a physical Vita.

![The main screen: Check, Build, Test and Get help side by side, with the project's files and latest result below](vitaforge/docs/images/tools.png)

## What's new in this preview

- **A clearer window.** Check, Build, Test and Get help are always shown, the suggested next step is highlighted, and a tool you can't use yet says what it needs.
- **Copy for AI.** When a build or test fails, VitaForge writes a question you can read, edit and paste into any AI you use. VitaForge sends nothing itself.
- **Fixes** for the faults found while testing 0.7.0, such as two windows saving at the same moment.

![A failed build: what went wrong, the Copy for AI button and the full report](vitaforge/docs/images/failed-build.png)

Star Hopper is a made-up game with an example build error.

See the [release notes](docs/RELEASE-0.7.1-PREVIEW.md) for what was tested and what is known not to work.

## What it can do

- **Build package:** builds a game's source with your own VitaSDK. If the game has no Vita build, VitaForge drafts one.
- **Test in emulator:** installs a package in Vita3K on Windows, presses buttons on a timer, takes screenshots and saves the result.
- **Help for drafted SDL2 games:** scales the picture to the Vita's screen, turns the Vita's buttons into key presses, and sends files a game writes next to itself to its own save folder.
- **Warnings about code that is likely to fail on a Vita.**
- **Image converter (experimental, command line):** shrinks and compresses a game's images. The game's own code must be changed to use the result.

## Test evidence

Results on a PC, in the Vita3K emulator and on a physical Vita are kept separate.

| Component | PC | Vita3K | Physical Vita |
|---|---|---|---|
| **Desktop workbench** | 318 tests run. Linux (WSL): 274 passed, 44 skipped. Windows: 244 passed, 74 skipped. None failed | See the games below | Not tested |
| **OpenTyrian**, build drafted by VitaForge | Builds | Starts, fills the screen in its own proportions, and a level can be played with the buttons and stick, with music and effects. A saved game loaded after reopening | Not tested |
| **LBreakoutHD**, build drafted by VitaForge | Builds | Starts, then crashes | Not tested |
| **Gigalomania**, build drafted by VitaForge, with a missing library and one small file added by hand | Builds | Playable with the mouse standing in for touch, with music and effects. A changed setting was kept after reopening | Not tested |
| **Core v0.6.1** (unchanged in this preview) | 667,370 checks passed on each of 32-bit and 64-bit x86 | `RECP00601` reported 16,389 of 16,389 checks passed | Not tested |
| **Licar hybrid** | Differential checks and replay matched the native game | Playable; see the [Licar demonstration](docs/LICAR.md) | Not tested |

### What has and hasn't been reviewed

The core, the desktop app and the new features were reviewed by separate AI sessions that did not write the code. **No outside person has reviewed any of it,** and none of the reviews used a physical Vita. The full Licar port was not part of these reviews.

- **Core v0.6.1:** the review found no wrongly translated instructions in its tests. It did find limits, the main one being that code using more than about 3.3 KB of stack can give a wrong result without an error. See [known limits](v06/README.md#known-limits).
- **Original desktop app from 0.6.1:** the review found four faults, which were fixed in 0.7.0.
- **Later features, including the new window and Copy for AI:** each was reviewed. The faults left for later are in the [release notes](docs/RELEASE-0.7.1-PREVIEW.md#known-problems).

An earlier roadmap said the core and desktop reviews would come before new features. They came after the features were built, but before 0.7.0 was released.

## What VitaForge supports

- **Desktop** creates local projects, inspects C/C++ source folders, reads Windows PE metadata and imports, and validates VPK structure. It saves each result and exports JSON, Markdown and plain text. After you confirm, it can also build source with VitaSDK and test a package in Vita3K.
- **Core** translates a limited subset of 32-bit x86 relocatable ELF objects to C. It is a separate experiment and is not connected to the desktop app.

> **Building and testing run code on your PC.** Inspecting only reads files. **Build package** runs the game's own build scripts, and **Test in emulator** runs the game inside Vita3K. Only build source and test packages that you made or trust. Testing also replaces any copy of the same game already installed in Vita3K. See the [security policy](SECURITY.md).

### How Licar tests the workflow

The Vita frontend and most physics run from the native Licar source. The hybrid build also calls VitaForge-generated code for drift state, lateral friction, braking friction, rear-wheel drive direction, and speed-dependent steering. The [Licar demonstration](docs/LICAR.md) shows the gameplay and replay evidence. The [example](examples/licar-friction/README.md) reproduces the longitudinal-friction translation with the source in this repository.

## Getting started

| Goal | Guide |
|---|---|
| Set up and use the desktop workbench | [Desktop guide](vitaforge/README.md) |
| Build and test the core | [Core setup, tests, and VitaSDK packaging](v06/README.md) |
| Review the evidence | [Release notes](docs/RELEASE-0.7.1-PREVIEW.md) and [core project status](PROJECT_STATUS.md) |
| View planned work | [Roadmap](#roadmap) |
| Understand the design | [Architecture and compatibility](docs/ARCHITECTURE.md) |

For a Linux or WSL Core build, install the prerequisites in the [Core guide](v06/README.md), then run `python3 -m venv v03/.venv`, `v03/.venv/bin/python -m pip install -r v04/requirements.txt`, and `./v06/test.sh` from the repository root. To build the Vita package, install VitaSDK and its samples, set `VITASDK` and `VITA_SAMPLES_DIR`, then run `./v06/build.sh`. Install the resulting `v06/build-vita/recomp_test_v061.vpk` in Vita3K with **File → Install Archive**.

## Roadmap

- [x] Verify core v0.6.1 on native 32-bit and 64-bit x86 and run the reference VPK in Vita3K.
- [x] Run the desktop P0.1 regression suite and Windows smoke test.
- [x] Run Licar on desktop and in Vita3K, and verify the native ARM replay.
- [x] Compare one translated Licar helper against the native reference on x86 and in Vita3K.
- [x] Add Build package, drafted Vita builds and Test in emulator to the desktop app.
- [x] Review core v0.6.1 and the original desktop app, using separate AI sessions.
- [ ] Fix the limits the core review found, then repeat the Vita3K run.
- [x] Run translated drift, traction and steering logic in the playable Licar build.
- [x] Record and reopen a deterministic race on the Vita3K filesystem.
- [ ] Measure sustained gameplay and audio quality on physical hardware.
- [ ] Test the core probe and Licar on physical PS Vita hardware.
- [ ] Use measured Licar instruction and runtime gaps to choose the next translation work.
- [ ] Complete the remaining [experimental release checks](docs/EXPERIMENTAL_RELEASE.md), including third-party notices for binary distribution.

See the [detailed roadmap](docs/ROADMAP.md) for milestones and verification evidence.

## Compatibility and limitations

VitaForge remains experimental.

- It does not convert Windows games automatically. PE inspection gives static evidence only.
- Drafted builds suit simple, single-program SDL2 games whose source code you have. They add no home screen art and no OpenGL setup, and they do not change the game's code.
- The translator accepts only a narrow i386 ELF probe format, and has [known limits](v06/README.md#known-limits) on stack and memory.
- Inspection can miss things. A clean report does not mean a game is ready to build.
- A package that builds, or stays running in Vita3K, may still not play correctly.
- Physical Vita hardware remains untested.

## Licence

Original VitaForge code in this repository is available under the MIT License in [`LICENSE`](LICENSE). Third-party material retains its own licence and attribution; see [`vitaforge/vendor/LICENSE`](vitaforge/vendor/LICENSE), [`vitaforge/vendor/NOTICE`](vitaforge/vendor/NOTICE), and the [Licar example’s CC0 notice](examples/licar-friction/CC0-1.0.txt).

## Contributing

See the [contributing guide](CONTRIBUTING.md) for the public contribution branch, development setup, and first contribution ideas. Use the [security policy](SECURITY.md) for sensitive findings.

VitaForge is an independent homebrew project. Sony Interactive Entertainment has no affiliation with it.
