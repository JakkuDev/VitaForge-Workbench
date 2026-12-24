# VitaForge roadmap

This roadmap follows measured compatibility and published test results. It does not promise support for any particular Windows game. VitaForge remains experimental, and emulator results do not show that something works on a physical Vita.

## 0.7.1 preview

This preview gives the desktop app a clearer window, adds **Copy for AI** for failed builds and tests, and fixes the faults found while testing 0.7.0. The [release notes](RELEASE-0.7.1-PREVIEW.md) list what was tested and the known problems.

## 0.7.0 preview

This preview added building and emulator testing to the desktop app:

- Build package, using your own VitaSDK
- drafted Vita builds for simple SDL2 games that have none, with saving, screen scaling and button mapping
- Test in emulator, using Vita3K on Windows
- warnings about code that is likely to fail on a Vita
- an experimental, command-line image converter

See its [release notes](RELEASE-0.7.0-PREVIEW.md).

### A change to the earlier plan

The previous roadmap said that the core and the desktop app would be independently reviewed before new features were added. **The reviews came later than promised:** after the new features were built, but before 0.7.0 was released.

They were done by separate AI sessions that did not write the code. No outside person has reviewed any part of VitaForge, and none of the reviews used a physical Vita.

| Part | Result of the AI review |
|---|---|
| Core v0.6.1, the i386-to-C translator | No wrongly translated instructions found in its tests. Three faults around the translation remain, listed under [known limits](../v06/README.md#known-limits) |
| Original desktop app (P0.1): projects, inspection, history and exports | Four faults found and fixed. Smaller ones are in the release notes |
| Build package, drafted builds, Test in emulator, screen and button help | Reviewed, with the faults left for later in the release notes |
| The new window, Copy for AI and the fixes in 0.7.1 | Reviewed. The small faults that the review found are fixed. |
| Image converter | Reviewed. Its output has not been tried in Vita3K or on a Vita |

The core's code has not changed since 0.6.1-rc2. Reviews by other people are welcome.

## Next

### Desktop workbench

- Add home screen (LiveArea) art and OpenGL support to drafted builds.
- Do more of what Gigalomania needed by hand: point out missing libraries, handle `sdl.h` and `SDL.h` being different names, and tell the game where its data is.
- Find out why the drafted LBreakoutHD crashes after starting.
- Close the known gaps in drafted save folders: settings containing `..` or a list of folders, folder names with spaces, and an incomplete list of paths written into a game's code.
- Try more games, including one that uses SDL's GameController support.

- Make inspection more complete: say which folders it did not read as code, skip and list a file that is too large instead of stopping, and stop treating `/*` inside quoted text as a comment.

### Hardware

- Test on a physical Vita. No physical Vita result exists yet for the core, drafted builds or Licar.

### Core and Licar

- Fix the three faults the core review found: a deep stack that overwrites the input values, old output left behind when an input is refused, and unrecognised sections that are ignored. The fixes change the generated C, so the Vita package must be rebuilt and run in Vita3K again.
- Add tests for the four cases the review found untested.

The native port uses upstream Licar revision `3fc1f3e48d0a1b1d6f159d61b3e2784734e1b7c7`. The hybrid build uses generated C for five vehicle-physics decisions. See [the Licar demonstration](LICAR.md).

- Measure audio continuity and sustained frame pacing on a physical Vita.
- Profile and improve larger maps such as LC1. The current renderer can spend tens of seconds building the map in Vita3K.
- Use the material-friction probe to test arithmetic right shift, sign branches and byte-register decrement. The full steering update and wheel-force calculation also need multiplication, signed division or fixed-point rounding that the stable profile does not handle.
- Keep native and hybrid builds separately identifiable, and test recorded saves across relaunch.

### Publishing

- Keep the setup guides, limits and test results accurate as the tools change.
- Settle third-party notices before sharing any ready-made VPK. Until then, releases are source only.
- Publish a release only after its evidence and known limits are written down.

The public repository contains the core, the desktop workbench and small example fixtures. It contains no game files.
