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

VitaForge provides a static translation testbed and a desktop workbench for investigating PS Vita ports. The translator turns supported i386 machine code into C for native builds. The workbench inventories source projects, reads PE metadata, and checks Vita packages.

## Latest progress

| Component | Verified results |
|---|---|
| **Core v0.6.1** | **667,370 checks passed on each native x86 architecture** (32-bit and 64-bit). The ELF, relocation, instruction rejection, and stack diagnostics passed. Clean builds produced byte-identical VitaSDK packages. Vita3K ran **RECP00601** and reported **16,389/16,389 passed**. |
| **Desktop P0.1** | **54 automated tests passed** on WSL and native Windows Python 3.13. A Windows UI smoke test covered project reopening, cancellation, deadlines, snapshot recovery, corrupt snapshot rejection, and report exports. |
| **Licar hybrid** | Five vehicle-physics functions translated at 150/150 i386 instruction sites. Differential checks and deterministic replay matched the native game. See the [Licar demonstration](docs/LICAR.md). |

The [v0.6.1-rc2 source prerelease](https://github.com/JakkuDev/VitaForge-Workbench/releases/tag/v0.6.1-rc2) contains Core and Desktop source, test fixtures, and a buildable Licar-derived example. The full Licar port and Vita packages are maintained separately.

## What VitaForge supports

- **Core** translates a limited subset of 32-bit x86 relocatable ELF objects to C. The current probe pipeline includes CPU flag tests, stack and memory fault checks, relocation diagnostics, and VitaSDK VPK builds.
- **Desktop** creates local projects, inspects C/C++ source trees, reads Windows PE metadata and imports, and validates VPK structure. It saves inspection snapshots and exports JSON, Markdown, and plain text. Imported binaries are treated as data.

### How Licar tests the workflow

The Vita frontend and most physics run from the native Licar source. The hybrid build also calls VitaForge-generated code for drift state, lateral friction, braking friction, rear-wheel drive direction, and speed-dependent steering. The [Licar demonstration](docs/LICAR.md) shows the gameplay and replay evidence. The [example](examples/licar-friction/README.md) reproduces the longitudinal-friction translation with the source in this repository.

## Getting started

| Goal | Guide |
|---|---|
| Build and test the core | [Core setup, tests, and VitaSDK packaging](v06/README.md) |
| Launch the desktop workbench | [Desktop installation and testing](vitaforge/README.md) |
| Review the evidence | [Core project status](PROJECT_STATUS.md) and [desktop verification handover](vitaforge/P0.1_HANDOVER.md) |
| View planned work | [Roadmap](#roadmap) |
| Understand the design | [Architecture and compatibility](docs/ARCHITECTURE.md) |

For a Linux or WSL Core build, install the prerequisites in the [Core guide](v06/README.md), then run `python3 -m venv v03/.venv`, `v03/.venv/bin/python -m pip install -r v04/requirements.txt`, and `./v06/test.sh` from the repository root. To build the Vita package, install VitaSDK and its samples, set `VITASDK` and `VITA_SAMPLES_DIR`, then run `./v06/build.sh`. Install the resulting `v06/build-vita/recomp_test_v061.vpk` in Vita3K with **File → Install Archive**. The [Desktop guide](vitaforge/README.md) gives the pinned dependency installation and launch commands for Windows and Linux/macOS.

## Roadmap

- [x] Verify core v0.6.1 on native 32-bit and 64-bit x86 and run the reference VPK in Vita3K.
- [x] Run the desktop P0.1 regression suite and Windows smoke test.
- [x] Run Licar on desktop and in Vita3K, and verify the native ARM replay.
- [x] Compare one translated Licar helper against the native reference on x86 and in Vita3K.
- [ ] Complete independent reviews of core v0.6.1 and desktop P0.1 before starting v0.7 or P1.
- [x] Run translated drift, traction and steering logic in the playable Licar build.
- [x] Record and reopen a deterministic race on the Vita3K filesystem.
- [ ] Measure sustained gameplay and audio quality on physical hardware.
- [ ] Test the core probe and Licar on physical PS Vita hardware.
- [ ] Use measured Licar instruction and runtime gaps to choose the next translation work.
- [ ] Complete the remaining [experimental release checks](docs/EXPERIMENTAL_RELEASE.md), including third-party notices for binary distribution.

See the [detailed roadmap](docs/ROADMAP.md) for milestones and verification evidence.

## Compatibility and limitations

VitaForge remains experimental. PE inspection provides static evidence only, and the translator currently accepts a narrow i386 ELF probe format. Arbitrary Windows game conversion is outside the current scope. Emulator results are available for the builds above. Physical Vita hardware remains untested.

## Licence

Original VitaForge code in this repository is available under the MIT License in [`LICENSE`](LICENSE). Third-party material retains its own licence and attribution; see [`vitaforge/vendor/LICENSE`](vitaforge/vendor/LICENSE), [`vitaforge/vendor/NOTICE`](vitaforge/vendor/NOTICE), and the [Licar example’s CC0 notice](examples/licar-friction/CC0-1.0.txt).

## Contributing

See the [contributing guide](CONTRIBUTING.md) for the public contribution branch, development setup, and first contribution ideas. Use the [security policy](SECURITY.md) for sensitive findings.

VitaForge is an independent homebrew project. Sony Interactive Entertainment has no affiliation with it.
