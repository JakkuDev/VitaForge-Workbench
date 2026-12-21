# VitaForge architecture

## Desktop workbench

The `vitaforge/` directory contains the Tkinter application. Tk handles interaction, the inspection worker reads the attached artifact, and the parent stores a snapshot after a successful worker result. `.vitaforge/project.json` stores attachment paths and snapshot references. JSON, Markdown and text reports live under `.vitaforge/reports/`. The app validates size limits, persists failed inspection results and offers recovery for a complete snapshot interrupted before manifest registration.

Source inspection inventories a C/C++ project's build and dependency evidence. PE inspection uses pefile to read architecture, CLR metadata and static imports. VPK inspection validates the ZIP structure, entry limits and metadata using one open archive. Each report states the scope of the inspection.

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

The desktop and core have separate entry points and release gates. The Licar hybrid calls the generated C through the same scalar probe ABI. A game wrapper marshals values and checks the result. Each generated function has mutable guest memory and flags, so Licar calls it serially from the game thread. The rest of the game uses native C. See [the Licar demonstration](LICAR.md).

## Compatibility

| Input or target | Scope |
| --- | --- |
| C/C++ project | Read-only porting inventory with bounded source and asset reads |
| Windows EXE or DLL | Static PE metadata/imports; runtime behavior and dynamic imports require separate evidence |
| i386 ELF object | Limited probe ABI and explicitly implemented instruction forms; relocations affecting code are rejected |
| PS Vita VPK | Structural and metadata checks on desktop; actual execution needs a separate test |
| Licar | Five verified gameplay routines through the i386-to-C probe ABI, with most of physics and the frontend compiled from native source |
