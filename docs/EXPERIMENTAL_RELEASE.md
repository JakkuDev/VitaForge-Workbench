# Experimental release checklist

Copy this list for each release and tick what applies to the exact version being released.

## Every release

- [ ] Run the full native 32-bit and 64-bit core suites from a clean tree.
- [ ] Run the desktop suite in Linux or WSL and on native Windows. Record how many tests passed, failed and were skipped, and why.
- [ ] Smoke test the desktop app on native Windows: create a project, check each file type, cancel, time out, recover a result and save all three kinds of report.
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

## 0.8.1 preview

A source-only safety and documentation update. The [release notes](RELEASE-0.8.1-PREVIEW.md) hold the results.

| Check | State |
|---|---|
| Review of the changes | The fixes were not given a separate review |
| Core suites | Not run again: the core is unchanged since 0.7.0 |
| Desktop suite, Linux and Windows | 527 tests run on each, none failed. The Windows run was on GitHub's test machine |
| Build package and Test in emulator on Windows | Not repeated |
| Real AI answers on this version | Not tried |
| Clean Windows PC setup | Not tried yet |
| Privacy and file check on the final copy | Done |
| Physical Vita | Not tested |

## 0.8.0 preview

A source-only release, so it contains no Vita packages. The [release notes](RELEASE-0.8.0-PREVIEW.md) hold the results.

| Check | State |
|---|---|
| Review of the new features | Done by separate AI sessions. Fixes made after a review were not all reviewed again |
| Security review of the AI features | Done by a separate AI session. It found two faults, which are fixed, and passed the later changes |
| Core suites | Not run again: the core is unchanged since 0.7.0 |
| Desktop suite, Linux and Windows | 522 tests run on each, none failed. The Windows run was on GitHub's test machine |
| Build package on Windows | Passed during development, with Gigalomania and PipeWalker. Not repeated on the final version |
| Test in emulator on Windows | Passed during development. Not repeated on the final version |
| ChatGPT, OpenAI and Claude answers | Not tested |
| Clean Windows PC setup | Not tried yet |
| Privacy and file check on the final copy | Done |
| Physical Vita | Not tested |

## 0.7.1 preview

Released on 24 December 2026, source only.


A source-only release, so it contains no Vita packages. The [release notes](RELEASE-0.7.1-PREVIEW.md) hold the results.

| Check | State |
|---|---|
| Review of the new window, Copy for AI and the first six fixes | Done by separate AI sessions |
| Core suites | Not run again: the core is unchanged since 0.7.0 |
| Desktop suite, WSL and Windows | 318 tests run on each, none failed |
| Build package on Windows | Passed with OpenTyrian |
| Test in emulator on the final version | Passed with OpenTyrian |
| Clean Windows PC setup | Not tried yet |
| Privacy and file check on the final copy | Passed |
| Physical Vita | Not tested |

## 0.7.0 preview

Released on 24 December 2026, source only. See its [release notes](RELEASE-0.7.0-PREVIEW.md).

## v0.6.1-rc2 source candidate

The source candidate adds a reproducible Licar-derived fixture and gameplay evidence to the existing MIT workbench. The previous Core results apply to unchanged Core runtime code. The Desktop candidate has targeted checks for report privacy. The included Licar-derived fixture exercises both host ABIs. The candidate contains neither Vita packages nor the debug-screen font. At that release, independent review, hardware testing and binary attribution were open. The core and desktop reviews were done later, for 0.7.0 preview.
