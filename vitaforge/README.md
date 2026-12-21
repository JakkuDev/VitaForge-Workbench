# VitaForge desktop workbench

VitaForge is a local porting workbench for PS Vita research. P0 provides project workspaces and persisted inspection snapshots for source folders, Windows executables and VPK packages.

It does **not** convert Windows games automatically, install dependencies, build projects, launch Vita3K or execute imported binaries. The separate experimental recompiler is not connected to this preview.

## Launch

Windows target: Python 3.13 with Tkinter and the Python launcher. A clean checkout does not need any VitaSDK or recompiler build artifacts. Install the one pinned desktop dependency only when you approve dependency installation, from the repository root:

    py -3.13 -m pip install --target vitaforge/deps -r vitaforge/requirements.txt

Then double-click vitaforge/VitaForge.cmd or run py -3.13 vitaforge/forge.py. The launcher keeps errors visible in its console. On Linux/macOS, use Python 3.11 or newer with Tk installed, create a virtual environment, install vitaforge/requirements.txt into it, and run python vitaforge/forge.py using that interpreter. For tests only, Tk and a graphical session are unnecessary. No dependency is installed automatically.

The legacy text commands remain available:

```sh
python vitaforge/forge.py source <folder>
python vitaforge/forge.py pe <file.exe-or-dll>
python vitaforge/forge.py vpk <file.vpk>
```

Build actions are intentionally disabled in P0. For the separate Core probe, use the [Core build guide](../v06/README.md) in the public checkout. `forge.py build` exits with an explanatory error and does not call WSL or another worktree.

## Using the workbench

1. Choose **New project** and select an empty parent location; VitaForge creates a named project folder. Or choose **Open folder** for an existing project.
2. In **Overview**, attach a source folder, an executable and/or a VPK package.
3. Choose **Inspect** on an artifact. Inspections run in a separate read-only worker with a two-minute deadline. Choose **Cancel inspection** to stop the worker; a canceled or timed-out run creates no snapshot.
4. Open **Inspections** to read the saved snapshot, switch between earlier snapshots in **History**, and export JSON, Markdown or text reports.

Each project stores local state under `.vitaforge/`:

- `.vitaforge/project.json` — project metadata, attachments and report history.
- `.vitaforge/reports/<inspection-id>/result.json` — structured inspection result.
- `.vitaforge/reports/<inspection-id>/report.md` — readable Markdown report.
- `.vitaforge/reports/<inspection-id>/report.txt` — plain-text report.

`.vitaforge/.gitignore` ignores local state if the project folder is a Git repository. Recent projects are remembered in the desktop config folder (`%APPDATA%\VitaForge` on Windows, `$XDG_CONFIG_HOME/vitaforge` or `~/.config/vitaforge` on Linux). Set `VITAFORGE_CONFIG_DIR` to override it.

Inspection capabilities are labelled **supported**, **experimental**, **unsupported** or **unknown**. Compatibility findings are separated from blockers, and package validation is not presented as emulator or hardware evidence. If a project folder contains a `vita.toml`, VPK inspection cross-checks it read-only.

If VitaForge exits after publishing a snapshot folder and before registering it in the project, open **Inspections → Recover snapshot** and select the finalized folder inside `.vitaforge/reports/`. Recovery requires all three report files. Incomplete folders and already registered snapshots are preserved.

## Testing

The P0 suite is offline and builds synthetic PE, source and VPK fixtures in temporary folders. It never launches a fixture or needs Vita3K or VPK build artifacts. `pefile` is required for the executable tests.

From the repository root, for example with a disposable virtual environment:

```sh
python3 -m venv /tmp/vitaforge-test-venv
/tmp/vitaforge-test-venv/bin/pip install -r vitaforge/requirements.txt
/tmp/vitaforge-test-venv/bin/python -m unittest discover -s vitaforge/tests -t . -v
```

On Windows:

```text
py -3.13 -m venv %TEMP%\vitaforge-test-venv
%TEMP%\vitaforge-test-venv\Scripts\pip install -r vitaforge\requirements.txt
%TEMP%\vitaforge-test-venv\Scripts\python -m unittest discover -s vitaforge\tests -t . -v
```

The portable check command runs the same offline regression suite without built VPKs:

```sh
python vitaforge/check.py
```

The Tkinter interface is presentation-only; backend behavior is covered by the offline suite. Perform a desktop smoke test after changing the UI: create a project, attach fixtures, run each inspection, reopen a snapshot and export both report formats.

## Report privacy

Reports and saved project history retain local paths, artifact names and source-derived findings. Review the complete export before sharing it. For public issues, prefer a synthetic fixture and share the minimum text needed to reproduce the finding. Earlier snapshots retain the fields they originally recorded.

Open trusted local VitaForge projects and keep their folders under your control. The GUI runs inspection in a separate process with a deadline. It uses the current account's filesystem permissions. See the [security policy](../SECURITY.md) for the operating boundary and private reporting route.

## Safety and provenance

- Imported executables and archives are read as untrusted data and are never executed.
- Local limits bound executable size, import counts, archive size/entry counts, metadata reads, manifests and reports (see `vitaforge/core/limits.py`).
- Unsafe archive paths, duplicate names, oversized entries and CRC errors become failed inspection snapshots or errors rather than being extracted.
- No dependencies are installed automatically.
- The source scanner, dependency knowledge and VPK/LiveArea validators are a pinned subset of <https://github.com/hammerill/ps-vita-porter> under the MIT licence; see `vendor/LICENSE` and `vendor/NOTICE`.
- PE parsing uses `pefile` (MIT). Capstone and pyelftools remain part of the separate v0.3/v0.4 recompiler pipeline and are not required by P0.

Development decisions and known limitations are recorded in [`DECISIONS.md`](DECISIONS.md).
