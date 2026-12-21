# VitaForge v0.6.1 recompiler probe

The v0.6.1 pipeline translates a constrained 32-bit i386 relocatable ELF object to C. It handles the arithmetic and direct control-flow instructions covered by the fixtures. The guest uses a 4 KiB flat address space and a probe-specific calling convention. A fault returns a nonzero status without updating the caller's result.

Input must contain one executable `.text` section and a `probe` entry at an instruction boundary. Relocations that affect `.text` are rejected with their offsets, types and symbol names. Effective addresses use 32-bit registers. Segment prefixes on memory accesses are rejected. LEA and NOP can carry segment prefixes because they do not access memory. Supported stack forms include 32-bit PUSH/POP (including ESP), near CALL and near RET with optional unsigned 16-bit stack cleanup. The translator does not load executables, link arbitrary ELF objects or translate Windows games.

## Input trust

Use the Core with trusted probe source and locally built ELF objects. The parser and generated guest have no sandbox or execution deadline. A supported guest loop can run indefinitely. Apply process-level limits when experimenting with generated code.

## Clean checkout setup

Use a Linux x86 host or WSL with Bash, GNU binutils, GCC with 32-bit multilib and UBSan support, `file`, GNU coreutils, Python 3.11+ and its venv module. The checked source baseline uses GCC 13.3. Different compiler versions can emit different instruction sequences.

With dependencies approved and available, create a Python environment and install the pins from the repository root.

```sh
python3 -m venv v03/.venv
v03/.venv/bin/python -m pip install -r v04/requirements.txt
./v06/test.sh
```

Set `PYTHON` to an absolute interpreter path if reusing an existing environment. The test driver compiles and runs native 32-bit and 64-bit suites, checks deterministic code generation and validates negative fixtures. For an environment that can compile 32-bit binaries but cannot execute them, `VITAFORGE_SKIP_HOST32=1` runs the native 64-bit suite and compiles the 32-bit suite. This mode cannot qualify the native 32-bit release gate.

## VitaSDK and Vita3K

Install VitaSDK and obtain its [samples checkout](https://github.com/vitasdk/samples). The build also needs CMake. The verified build used samples revision `974d32b`. The sample checkout must contain `common/debugScreen.c` and its header. The default is a sibling directory named `samples`.

```sh
export VITASDK=/path/to/vitasdk
export VITA_SAMPLES_DIR=/path/to/samples
./v06/build.sh
```

The build runs the host tests, cross-compiles generated fixture sources, normalizes the generated ZIP metadata and verifies `v06/build-vita/recomp_test_v061.vpk`. In Vita3K install the VPK through **File → Install Archive**, launch **Recompilation Test v0.6.1** (`RECP00601`), and record the main suite result. The expected screen shows 16,389 passed and zero failed. On the configured Windows/WSL setup, `./v06/deploy.sh --check` confirms the installed files match this build. The host-only differential oracles do not run inside the Vita package.

See [PROJECT_STATUS.md](../PROJECT_STATUS.md) for separate host, emulator and physical Vita results.
