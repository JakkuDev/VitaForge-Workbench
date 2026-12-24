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

## P1 decisions (December 2026)

- **P1-01 — Confirmed emulator test.** A VPK may be run in Vita3K after the user confirms. Window and process handling is in `vitaforge/emu/`. Inspection (`core/`) still starts no programs. Replaces the P0-04 and P0-07 statements that nothing is executed.
- **P1-02 — Confirmed package build.** The separate job runner that P0-04 asked for is `vitaforge/builder/`; its adapter is porter's `vita build`, vendored from commit `a407847`. It builds a copy of the attached folder, on Linux or through WSL. Only `builder/command.py` may reach WSL. This is not a sandbox: the project's build scripts have the user's access.
- **P1-03 — Parent-only persistence.** Workers return observations; the app builds and saves the result, stores a built VPK under `packages/` with its hash in the name, and attaches it.

- **P1-04 — Draft Vita builds.** Where a source has none, `core/port_draft.py` writes a CMake draft from the source (deterministic, no code changes, no model). It lives in the project's `vita-port/<source>/` (one per source path; a source's own build, also in a subfolder, is used instead), overlays the build copy and is never overwritten.

- **P1-05 — Stopping and identity.** An emulator test is asked to stop and finishes an install first; no limit cuts off an install that is still moving. A draft's title ID and save folder come from its project and source, never from the game's name alone.

- **P1-06 — Image converter.** `textures/` runs on the PC and is separate from inspection and builds. Decoding and resizing is Pillow, compression is Intel's compressor through `ispc_texcomp` (MIT); both are optional and loaded only by `forge.py images`. On sampled game art ispc_texcomp scored about 3 to 4 dB better than Pillow's own DXT encoder and about 2 to 2.5 dB better than etcpak. Sheets are powers of two because vitaGL (`0346b5f`) rounds compressed textures up to that, at most 4096 pixels. Recipes hold only facts about a game's file names and drawing, never its code or art.

- **P1-07 — Copy for AI.** `core/ask_ai.py` writes the prompt from chosen result fields and at most 40 log lines, never from `details_text` or the game's files. Only fixed text is outside the marker lines. The app makes no network request; connecting an AI would be a separate decision.

## Known limitations

- The Tkinter interface has not been exercised under an automated GUI harness in the headless development environment; backend and compatibility behavior are covered by the offline suite. A manual desktop smoke test is still required on the Windows/Tk target.
- Recent-project state is per user profile; there is no cloud sync, workspace export/import or concurrent-edit locking.
- Attachments are single-valued per artifact kind (one source folder, one executable, one VPK). Previous reports retain references to the paths used at the time.
- `pefile` is optional at the application import level but required to run executable inspections. Without it, an executable inspection is saved as an error snapshot explaining how to install the local dependency; it is never installed automatically.
- Source scan heuristics and static PE imports can produce false positives/negatives. Dynamic loading, packed executables, flags and runtime behaviour are not resolved in P0.
- VPK inspection is static validation. The emulator test is separate; physical hardware behaviour remains `unknown`.
- Local archive limits reject packages above 512 MiB compressed or unpacked, over 20,000 entries, or with oversized `eboot.bin`/metadata entries. These are inspection limits, not Vita package limits.
- `forge.py build` stays disabled; builds are started from the app.
- Drafted builds cover simple single-program projects; libraries must already be present in VitaSDK. Files outside the attached folder are not available to the build.
- `vitaforge/check.py` still depends on a built v0.5 VPK and a host Windows executable for its optional PE check; P0 adds a separate offline suite for the new services.
