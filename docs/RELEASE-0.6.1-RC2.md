# VitaForge v0.6.1-rc2

This source release candidate includes the i386-to-C core, the Desktop P0.1 workbench, a reproducible Licar-derived braking probe, and evidence from an experimental Vita3K gameplay integration.

- [Core setup and test commands](../v06/README.md)
- [Desktop setup and verification](../vitaforge/README.md)
- [Licar demonstration and limitations](LICAR.md)
- [Architecture](ARCHITECTURE.md)
- [Contributing](../CONTRIBUTING.md)

Core's existing native 32-bit and 64-bit suites each passed 667,370 checks. The RECP00601 emulator package passed 16,389 checks. Desktop P0.1 passed 54 tests and native Windows application smoke testing. This candidate adds a standalone Licar fixture and a targeted Desktop privacy fix. The scanner no longer copies raw decompiler settings or plan text into reports. Markdown exports render input-derived report text without active links or images. The Core runtime files remain at their previously verified versions.

Independent review and physical Vita tests remain open. This candidate ships source. VitaSDK-linked binary attribution must be resolved before VPK distribution. VitaForge's original workbench code is MIT-licensed. The vendored scanner retains its own MIT notices, and the Licar-derived calculation retains its upstream CC0 provenance.
