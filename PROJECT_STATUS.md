# VitaForge project status

This page covers the core translator. For the desktop app, see the [0.8.0 preview release notes](docs/RELEASE-0.8.0-PREVIEW.md). The core's code is the same in 0.8.0 preview as in v0.6.1-rc2.

## Independent review of v0.6.1

A separate AI session that did not write the code reviewed the core at v0.6.1-rc2 on 24 December 2026. **It was not reviewed by an outside person,** and nothing in the review ran in Vita3K or on a Vita.

- **Result:** no wrongly translated instructions in about 266,000 single-instruction runs and 1,375 random C programs, each with 3,000 inputs. About 235,000 damaged input files caused no crash or hang.
- **Repeated:** both native suites passed again, 667,370 checks each on 32-bit and 64-bit. The Licar example passed 144 on each.
- **Faults found, not fixed yet:** a deep stack can overwrite the input values and still report success, a refused input leaves old output behind, and an unrecognised section that applies to the code is ignored. See [known limits](v06/README.md#known-limits).
- **Gaps in the tests:** planted errors in four cases were not caught by the behaviour tests: OR not clearing the carry flag, negative address offsets, stack cleanup above 255 bytes, and refusing code that ends mid-instruction. The current code handles all four correctly.

## Published source prerelease

[Workbench v0.6.1-rc2](https://github.com/JakkuDev/VitaForge-Workbench/releases/tag/v0.6.1-rc2) is the version the core results below apply to. The tagged export passed 56 Desktop tests in WSL and native Windows. The Licar-derived example passed 144 checks on each native x86 ABI. The separate hybrid demonstration executes five translated vehicle-physics functions in Vita3K. Broader adversarial security testing, physical Vita verification and the notices required for distributing VitaSDK-linked binaries remain open.

## v0.6.1 validation and stack semantics

The translator validates the ELF32 i386 relocatable object, executable text, probe symbol and instruction boundaries. Unresolved text relocations report offset, type and symbol. Memory-access segment overrides, 16-bit addresses and unsupported control-flow prefixes fail with diagnostics. LEA and NOP may carry segment prefixes because they do not access memory. The stack fixture covers near RET cleanup, PUSH ESP, PUSH through ESP-relative memory, POP ESP, bounds faults and unchanged output on failure.

- **Native 64-bit:** reran the full x86-64 suite at `23cff91`. All 667,370 checks passed with UBSan and bounds instrumentation. Six rejection fixtures and five malformed ELF checks passed. The baseline and repeated generated output for every positive fixture matched byte for byte.
- **Native 32-bit:** all six binaries ran natively in direct WSL. Passed 16,389 main, 65,537 byte flags, 41,968 arithmetic, 393,702 byte register, 149,760 flag helper and 14 stack checks (667,370 total).
- **VitaSDK:** verified `v06/build-vita/recomp_test_v061.vpk` and cross-compiled all four generated fixtures. The working checkout and clean source export produced byte-identical VPKs after ZIP metadata normalization (SHA-256 `2b87735c0b480ce4e97a89c466d4b7bc42e7dbf407da5a84471c9403e12e8477`). v0.6.1 uses `RECP00601`, preserving the previous emulator installation. The final verification rebuild reproduced the same SHA-256.
- **Vita3K:** verified the installed bytes against the documented VPK and ran RECP00601 on Windows Vita3K v0.2.1 build 4710-084de54bd. The display reported 16,389/16,389, zero failures and PASS. Physical Vita hardware remains untested.
- **Independent QA:** reviewed by a separate AI session, not by an outside person. See [the review](#independent-review-of-v061) above. An opt-in GitHub Actions workflow can run the full native host suite. It has to be started by hand.

See [the v0.6.1 build guide](v06/README.md) for clean setup. The short commit names on this page come from earlier development history and are not in this repository.

## v0.6.1 Stage 2 (development history)

The recovered test fixtures now run automatically in ./v06/test.sh. Native x86 assembly supplies the expected arithmetic results and CPU flags. The expected branch results and byte-register results are worked out in C. Signed and unsigned branch masks, edge and seeded operands, byte-register extraction and preservation, and unsupported flag-dependent operations are covered.

Per native architecture (32-bit and 64-bit, UBSan/bounds enabled):
- Main suite: 16,389/16,389.
- Exhaustive 8-bit CMP/TEST: 65,537/65,537 (including one invalid length).
- 32-bit arithmetic/branches: 41,968/41,968.
- Byte registers: 393,702/393,702.
- Direct arithmetic/flag helpers: 149,760/149,760.
- Total: 667,356/667,356 each; four diagnostic fixtures pass.

Reproducibility: main generated source matches the tracked baseline; all three positive fixture translations are byte-identical when repeated. Static accepted instruction sites: main 55/55, flag8 72/72, arith32 367/367, bytes 52/52. These are not complete x86 instruction or path coverage.
VitaSDK: main VPK built and verified; generated fixture sources cross-compiled to ARM objects. Native x86 differential oracles are host-only. No Stage 2 emulator or hardware execution yet. Remaining stages address ELF validation, instruction safety, memory/stack faults, RET/PUSH/POP, segment overrides, setup and final QA.


## v0.6.1 Stage 1 (development history)

Stage 1 recovers the interrupted work on top of v0.6 (`3af293d`):
- Restored PUSH/POP translation, which had been accidentally dropped while consolidating control-flow handling.
- Indirect CALL/JMP targets (registers or memory) are now rejected with translation diagnostics instead of being mis-translated.
- 8-bit CMP and TEST use 8-bit ZF/SF/CF/OF semantics; 32-bit behavior is unchanged.
- Unsupported operand widths are rejected explicitly: CMP/TEST accept 1- or 4-byte operands; 16-bit PUSH/POP forms are rejected.
- Added regression fixtures `v06/fixtures/flag8.s` with `v06/suite_flags.c` (exhaustive 65,536 byte-pair check), plus `indirect.s`, `width16.s`, and `unsupported.s`.

Host results for this stage:
- **Native 32-bit (Ubuntu host):** main suite 16,389/16,389; 8-bit flags suite 1,025/1,025; all diagnostics PASS.
- **Native 64-bit (Ubuntu host):** main suite 16,389/16,389; 8-bit flags suite 1,025/1,025.
- **Reproducibility:** repeated translations are byte-identical and match committed `v06/translated.c`.
- **Vita cross-build:** `./v06/build.sh` produced and verified `recomp_test_v06.vpk`; Vita3K and hardware were not re-run for Stage 1.

Stage 1 limitations: indirect calls/jumps are rejected rather than supported; only 1-byte and 4-byte CMP/TEST are supported; POP accepts only 32-bit registers; PUSH accepts 32-bit register/memory/immediate operands; 8-bit memory destinations, 16-bit operand forms, 8-bit arithmetic/logic, and JS/JNS branches remain unsupported.

## Historical release v0.6

The commands and RECP00006 package below describe the historical v0.6 checkout at `3af293d`. The current version builds and checks RECP00601. Use the same toolchain and Python environment as v0.4/v0.5, along with host multilib support (`gcc-multilib`) for 32-bit native test execution. Install v06/build-vita/recomp_test_v06.vpk via Install Archive in Vita3K.

### Test Results & Verification
- **Native 32-bit (Ubuntu host):** 16,389/16,389 passed (16,384 comparisons plus 5 invalid-length checks).
- **Native 64-bit (Ubuntu host):** 16,389/16,389 passed.
- **Vita3K (Emulator):** 16,389/16,389 passed.
- **Deployment & Package:** Installed package matches the latest build (`RECP00006`).
- **Diagnostics & Reproducibility:** Unsupported instruction diagnostics passed; generated source is reproducible.
- **Static Coverage:** 55/55 instructions.

## Previous releases
- **v0.5**: Added 32-bit register-destination AND and OR with zero flag handling, arithmetic and input flags probes (32,778 checks total).
- **v0.4**: Automated v0.3 probe (16,389 checks).

## Pipeline

1. Compile guest probe.c to a 32-bit x86 ELF object with GCC (-m32 -O2 -fno-pie -fno-stack-protector). translate.py uses pyelftools and Capstone to translate instructions to C.
2. Run ./v06/test.sh for host checks. Native C is the reference.
3. Cross-compile with VitaSDK and verify archive CRC, filenames, executable signature, and title ID via ./v06/verify.sh.
4. In Vita3K use File > Install Archive for RECP00601. The current v0.6.1 result is recorded above: 16,389 passed, zero failed on Vita3K v0.2.1 build 4710-084de54bd.

## Next milestone

Fix the three faults from the review, add the missing tests, then rebuild the package and run it in Vita3K again. After that, use a measured game workload to prioritize the next instruction and runtime features.
