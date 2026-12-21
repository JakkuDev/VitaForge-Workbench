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

### Licar native Vita reference

Use the pinned upstream Licar revision `3fc1f3e48d0a1b1d6f159d61b3e2784734e1b7c7` as a practical porting workload while retaining its upstream licence and provenance.

- Improve Vita audio and controls.
- Add replay persistence and repeatable gameplay checks.
- Measure sustained Vita3K performance and test physical hardware when available.
- Keep the desktop SDL2 build and native ARM Vita build clearly distinguished.

The original desktop SDL2 frontend reached LC1. The native Vita reference reached the LC1 driving view in Vita3K, and a deterministic replay passed six state checkpoints. This is source compilation for ARM, not proof that the x86 recompiler supports Licar or general Windows games.

### Real-workload recompiler experiments

- Continue the isolated interpolation-helper comparison, which matched 81/81 cases on native 32-bit x86, native 64-bit x86 and ARM in Vita3K.
- Use replay output and other isolated routines to identify useful x86 input candidates.
- Record instruction coverage, runtime assumptions, unsupported operations and differential results before selecting new translator features.
- Prioritize correctness and diagnostics from measured blockers. Do not claim support based on static translation alone.

### Public workbench and community use

- Keep clean setup, build, architecture, limitations and test evidence accurate as the tools change.
- Accept issue reports and contributions with reproducible inputs and clear scope.
- Complete independent core and desktop reviews and keep the experimental release checklist current.
- Review third-party notices before distributing VPKs or bundled dependencies.
- Publish releases only after their evidence and known limitations are documented.

The public repository contains VitaForge core and desktop source. Forge Manager remains a separate supporting tool and is not part of this repository.
