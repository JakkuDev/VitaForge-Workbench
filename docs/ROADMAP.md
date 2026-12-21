# VitaForge roadmap

This roadmap follows measured compatibility and published verification. It does not promise support for arbitrary Windows games. VitaForge remains experimental, and emulator results do not establish physical Vita compatibility.

## Current milestones

### v0.6.1 core stability — implementation complete, independent review pending

- Preserve the documented i386 ELF input boundary and reject unsupported instructions, operands, relocations and memory forms with diagnostics.
- Keep the native 32-bit and 64-bit regression suites reproducible. The current suite passes 667,370 checks on each architecture, including diagnostic fixtures.
- Keep the VitaSDK build repeatable. The `RECP00601` package passed 16,389 checks in Vita3K.
- Obtain independent review of the current core changes and resolve any release-blocking findings.
- Maintain separate emulator and physical Vita evidence. Physical hardware testing has not been completed.

### Desktop P0.1 stability — implementation complete, independent review pending

- Maintain safe, bounded, read-only inspection of source trees, PE metadata and VPK structure.
- Preserve project persistence, report exports, cancellation, deadlines and recovery behavior.
- Keep the 54-test regression suite and Windows smoke evidence current.
- Obtain independent review. Start P1 only after the P0.1 stability gate is accepted.

## Next development work

### Licar native and hybrid Vita builds

The native port uses upstream Licar revision `3fc1f3e48d0a1b1d6f159d61b3e2784734e1b7c7`. The hybrid build uses generated C for drift state and friction, longitudinal braking friction, rear-wheel drive direction, and the speed-dependent steering coefficient. Tests compare each selection against the native reference and verify a complete deterministic replay. See [the Licar demonstration](LICAR.md).

- Measure audio continuity and sustained frame pacing on a physical Vita.
- Profile and improve larger maps such as LC1. The current renderer can spend tens of seconds building the map in Vita3K.
- After Core review, use the material-friction probe to test arithmetic right shift, sign branches, and byte-register decrement. The full steering update and wheel-force calculation also depend on multiplication, signed division or fixed-point rounding that the stable profile does not handle.
- Keep native and hybrid artifacts independently identifiable and test recorded saves across relaunch.

### Public workbench and community use

- Keep clean setup, build, architecture, limitations and test evidence accurate as the tools change.
- Accept issue reports and contributions with reproducible inputs and clear scope.
- Complete independent core and desktop reviews and keep the experimental release checklist current.
- Review third-party notices before distributing VPKs or bundled dependencies.
- Publish releases only after their evidence and known limitations are documented.

The public repository contains the VitaForge core, desktop workbench and reproducible example fixtures.
