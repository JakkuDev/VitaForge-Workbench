# P0 development decisions and limitations

## Decisions

- **P0-01 — Reuse existing components.** Continue using the pinned `ps-vita-porter` subset for source scanning and VPK validation, and `pefile` for PE metadata. No new third-party dependency was added for P0.
- **P0-02 — Project layout.** A project is a folder with `.vitaforge/project.json` plus immutable per-inspection folders under `.vitaforge/reports/`. The original inspection result is retained as JSON, with generated Markdown and text alongside it; history is never overwritten.
- **P0-03 — Upstream compatibility without duplication.** P0 does not create a second port configuration format. If a project contains an upstream-style `vita.toml`, VPK inspection reads it for cross-checks; desktop state stays in `.vitaforge/`. Future port settings can adopt `vita.toml` directly.
- **P0-04 — Build isolation.** The previous build action targeted a fixed WSL worktree from the UI. It is disabled in the GUI and CLI rather than extended. P0 performs no subprocess execution at all.
- **P0-05 — Backend/UI separation.** `vitaforge/core/` contains pure services and has no Tkinter imports. `vitaforge/ui/` consumes structured results and never parses files or writes project JSON directly.
- **P0-06 — Untrusted inputs.** Selected files are opened read-only. Parser limits live in `core/limits.py` and can be tightened in tests. Failed inspections are still saved as `status: error` snapshots with blockers, so failures are visible in history.
- **P0-07 — Capability vocabulary.** Every report uses exactly `supported`, `experimental`, `unsupported` and `unknown`. Automatic conversion and execution are explicitly unsupported; the separate recompiler is described only as experimental and unconnected.
- **P0-08 — Core isolation.** The v0.6 core commit (`3af293dd5b936d3c3f5b2e59a60127263cddcb6d`) was not inspected, integrated, built or modified by P0. The UI contains no reference to the v0.6 worktree.
- **P0-09 — Recovery and coordination.** Project and workspace JSON writes are atomic in the destination directory. Project switching and attachment changes are blocked while an inspection job is running so a late result cannot overwrite another project's state.
- **P0-10 — Tests.** Offline tests use synthetic PE, source and VPK fixtures generated inside temporary directories. No real game binary is required, and no fixture is executed.

## Known limitations

- The Tkinter interface has not been exercised under an automated GUI harness in the headless development environment; backend and compatibility behavior are covered by the offline suite. A manual desktop smoke test is still required on the Windows/Tk target.
- Recent-project state is per user profile; there is no cloud sync, workspace export/import or concurrent-edit locking.
- Attachments are single-valued per artifact kind (one source folder, one executable, one VPK). Previous reports retain references to the paths used at the time.
- `pefile` is optional at the application import level but required to run executable inspections. Without it, an executable inspection is saved as an error snapshot explaining how to install the local dependency; it is never installed automatically.
- Source scan heuristics and static PE imports can produce false positives/negatives. Dynamic loading, packed executables, flags and runtime behaviour are not resolved in P0.
- VPK inspection is static validation. Vita3K launch and physical hardware behaviour are explicitly `unknown`; no emulator or device integration exists yet.
- Local archive limits reject packages above 512 MiB compressed or unpacked, over 20,000 entries, or with oversized `eboot.bin`/metadata entries. These are inspection limits, not Vita package limits.
- The build action is disabled. Re-enabling builds requires a separate project-scoped job runner and a versioned adapter for an approved build target.
- `vitaforge/check.py` still depends on a built v0.5 VPK and a host Windows executable for its optional PE check; P0 adds a separate offline suite for the new services.
