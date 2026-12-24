# Experimental release checklist

Copy this list for each release and tick what applies to the exact version being released.

## Every release

- [ ] Run the full native 32-bit and 64-bit core suites from a clean tree.
- [ ] Run the desktop suite in Linux or WSL and on native Windows. Record how many tests passed, failed and were skipped, and why.
- [ ] Smoke test the desktop app on native Windows: create a project, inspect each file type, cancel, time out, recover a snapshot and export all three reports.
- [ ] On Windows, run Build package on a game with source, then Test in emulator on the result.
- [ ] Follow the setup guide on a clean Windows PC.
- [ ] Get a review of the core and desktop changes from someone, or a separate AI session, that did not write them. Say which it was.
- [ ] Keep PC, Vita3K and physical Vita results separate, with versions and package hashes.
- [ ] Check tracked files, history and release files for credentials, personal details, local data, game files and anything that may not be shared.
- [ ] Check public links, dependency versions, compatibility statements and known problems.
- [ ] Check the published branch and tag.
- [ ] Get the maintainer's approval before publishing or changing who can see the repository.

## Only when sharing a ready-made VPK

- [ ] Build it with the recorded VitaSDK and samples revisions. Compare generated C and VPK hashes between independent build directories.
- [ ] Install and run that exact VPK in Vita3K. Record title ID, emulator version, package hash and screen result.
- [ ] Confirm third-party notices, including the VitaSDK sample code linked into it.

## 0.7.0 preview

A source-only release, so it contains no Vita packages. The [release notes](RELEASE-0.7.0-PREVIEW.md) hold the results.

| Check | State |
|---|---|
| Core review | Done by a separate AI session. No change to the core's code |
| Original desktop app review | Done by a separate AI session. Four faults found and fixed. |
| New feature reviews | Done by separate AI sessions |
| Core suites on the final copy | 667,370 of 667,370 passed on each of 32-bit and 64-bit. Licar example: 144 of 144 on each |
| Desktop suite | 248 run in WSL (22 skipped) and on Windows (74 skipped), none failed |
| Windows smoke test, Build package and Test in emulator | Main paths passed. Six smaller faults are in the release notes |
| Clean Windows PC setup | Not tried yet |
| Privacy and file check on the final copy | Done, nothing found |
| Physical Vita | Not tested |

## v0.6.1-rc2 source candidate

The source candidate adds a reproducible Licar-derived fixture and gameplay evidence to the existing MIT workbench. The previous Core results apply to unchanged Core runtime code. The Desktop candidate has targeted checks for report privacy. The included Licar-derived fixture exercises both host ABIs. The candidate contains neither Vita packages nor the debug-screen font. At that release, independent review, hardware testing and binary attribution were open. The core and desktop reviews were done later, for 0.7.0 preview.
