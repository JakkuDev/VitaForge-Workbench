<div align="center">

<img src="assets/banner.png" alt="VitaForge PS Vita porting workbench banner" width="900">

# VitaForge

**Forging a new future for PS Vita game porting.**

![Version](https://img.shields.io/badge/version-0.6.1-purple)
![Status](https://img.shields.io/badge/status-experimental-orange)
![Platform](https://img.shields.io/badge/platform-PS%20Vita-blue)
![Development](https://img.shields.io/badge/development-active-brightgreen)

An experimental game-porting toolkit, static recompiler and development workbench for the PlayStation Vita.

</div>

---

## About VitaForge

<img src="assets/logo.png" alt="VitaForge logo" width="220" align="right">

VitaForge is an independent development project exploring new ways to bring existing games and software to the PlayStation Vita.

The project aims to reduce the technical barriers involved in game porting by combining static recompilation, automated analysis, build tools and an accessible graphical development environment.

Rather than relying entirely on traditional emulation, VitaForge explores translating supported x86 machine code into software capable of running natively on the PS Vita.

## Latest progress

| Component | Verified results |
|---|---|
| **Core v0.6.1** | **667,370 checks passed on each native x86 architecture** (32-bit and 64-bit). The ELF, relocation, instruction rejection, and stack diagnostics passed. Clean builds produced byte-identical VitaSDK packages. Vita3K ran **RECP00601** and reported **16,389/16,389 passed**. |
| **Desktop P0.1** | **54 automated tests passed** on WSL and native Windows Python 3.13. A Windows UI smoke test covered project reopening, cancellation, deadlines, snapshot recovery, corrupt snapshot rejection, and report exports. |
| **First game port: Licar** | The original SDL2 build reached racing on LC1 on desktop. The native Vita build reached the LC1 driving view in Vita3K, and its deterministic ARM replay passed **six game-state checkpoints**. |

This source preview contains the core and desktop components. The Licar port is a separate local development build.

## What VitaForge supports

- **Core** translates a limited subset of 32-bit x86 relocatable ELF objects to C. The current probe pipeline includes CPU flag tests, stack and memory fault checks, relocation diagnostics, and VitaSDK VPK builds.
- **Desktop** creates local projects, inspects C/C++ source trees, reads Windows PE metadata and imports, and validates VPK structure. It saves inspection snapshots and exports JSON, Markdown, and plain text. Imported binaries are treated as data.

### How Licar tests the workflow

The playable Vita build compiles Licar's C source directly for ARM. In a separate **x86 static translation** experiment, VitaForge translated an upstream interpolation helper and matched the native Licar reference on **81/81 cases** on native 32-bit x86, native 64-bit x86, and ARM in Vita3K. The replay hex decoder exposed unsupported sign-extension and conditional-move instructions. These are concrete inputs for expanding translation coverage.

## Getting started

| Goal | Guide |
|---|---|
| Build and test the core | [Core setup, tests, and VitaSDK packaging](v06/README.md) |
| Launch the desktop workbench | [Desktop installation and testing](vitaforge/README.md) |
| Review the evidence | [Core project status](PROJECT_STATUS.md) and [desktop verification handover](vitaforge/P0.1_HANDOVER.md) |
| View planned work | [Roadmap](#roadmap) |
| Understand the design | [Architecture and compatibility](docs/ARCHITECTURE.md) |

## Roadmap

- [x] Verify core v0.6.1 on native 32-bit and 64-bit x86 and run the reference VPK in Vita3K.
- [x] Run the desktop P0.1 regression suite and Windows smoke test.
- [x] Run Licar on desktop and in Vita3K, and verify the native ARM replay.
- [x] Compare one translated Licar helper against the native reference on x86 and in Vita3K.
- [ ] Complete independent reviews of core v0.6.1 and desktop P0.1 before starting v0.7 or P1.
- [ ] Add Vita audio and replay persistence to Licar, then measure sustained gameplay performance.
- [ ] Test the core probe and Licar on physical PS Vita hardware.
- [ ] Use measured Licar instruction and runtime gaps to choose the next translation work.
- [ ] Complete the remaining [experimental release checks](docs/EXPERIMENTAL_RELEASE.md), including third-party notices for binary distribution.

See the [detailed roadmap](docs/ROADMAP.md) for milestones and verification evidence.

## Compatibility and limitations

VitaForge remains experimental. PE inspection provides static evidence only, and the translator currently accepts a narrow i386 ELF probe format. Arbitrary Windows game conversion is outside the current scope. Emulator results are available for the builds above. Physical Vita hardware remains untested.

## Licence

Original VitaForge code in this repository is available under the MIT License in [`LICENSE`](LICENSE). Third-party material retains its own licence and attribution; see [`vitaforge/vendor/LICENSE`](vitaforge/vendor/LICENSE) and [`vitaforge/vendor/NOTICE`](vitaforge/vendor/NOTICE).

## Contributing

Contributions, technical discussions, bug reports and compatibility research are welcome as the project develops.

Areas of interest include:

- Reverse engineering.
- Static recompilation.
- ARM architecture.
- x86 instruction semantics.
- PS Vita homebrew development.
- Graphics and audio compatibility.
- Automated testing.
- User interface development.

## Disclaimer

VitaForge is an independent research and development project. It is not affiliated with, endorsed by or sponsored by Sony Interactive Entertainment.

VitaForge is intended for legitimate software development, homebrew, preservation and authorised game porting.

Users are responsible for ensuring they have the necessary rights to any software they use with this toolkit.

---

<div align="center">

**VitaForge**

Built for the community. Forged for the Vita.

</div>
