# VitaForge 0.8.1 preview

This is a safety and documentation update to [0.8.0](RELEASE-0.8.0-PREVIEW.md). It adds no new features.

**If you use the AI features in 0.8.0, please update.**

**Nothing in this release has been tested on a physical Vita.** This is an early preview: many games will not build or run without changes to their code. The AI features are still experimental.

## Fixed

- **On Windows, an AI could read a file outside the game folder.** This happened if the game folder held a junction, which is a Windows shortcut to another folder. **Try to fix it** now skips junctions, as it already skipped links.
- **A stopped build could still be sent to the AI.** When VitaForge stopped a build because it asked for a blocked file, that build's errors and log could still go with a later message. That result now offers no **Try to fix it**, and its errors and log are left out of the chat and copied questions.
- **The repair record held messages that were never sent.** A message refused because it held your AI key was still saved on your PC as "sent". The record now holds only what was sent.
- **Hidden characters did not show** in the repair windows, although they were sent. They now appear as marks such as `[U+202E]`.
- **The Build package window said your source folder is not changed.** That was wrong: a game's own build scripts can change it. The window now says so.

The guides have also been rewritten for beginners, with a way to check a first game before you install anything else.

## Before you use it

- **Building and testing run code on your PC.** Only a build that includes an AI's changes is limited. Other builds and tests have no sandbox. Only build source and test packages that you made or trust, and back up important files first. See the [security policy](../SECURITY.md).
- **AI changes are built before anyone reviews them.**
- **Testing replaces an installed game with the same title ID** in Vita3K, and a game can change its saves.

## What was tested

### On a PC

| Where | Passed | Skipped | Failed |
|---|---:|---:|---:|
| Desktop app, Linux, Python 3.12, with VitaSDK | 519 | 8 | 0 |
| Desktop app, Windows, Python 3.13, on GitHub's test machine | 454 | 73 | 0 |
| Desktop app, Linux, Python 3.13, on GitHub's test machine | 446 | 81 | 0 |

Tests are skipped when they need the other system, VitaSDK or optional packages. The AI tests use stand-ins and contact no real service.

The core is unchanged since 0.7.0 and its checks were not run again.

**This exact version has not been tried by hand on a Windows PC, in Vita3K or with a real AI.** The new junction check ran on GitHub's Windows test machine. The results from games in the [0.8.0 notes](RELEASE-0.8.0-PREVIEW.md#in-vita3k) were not repeated.

**The setup guide has not been tried on a clean Windows PC yet.** If a step doesn't work for you, please report it.

### On a physical Vita

Nothing has been tested.

## Reviews

The first four faults were found by a different AI model reviewing 0.8.0, and each was reproduced with made-up files and keys before it was fixed. The fixes and the new window text have tests or were read, but were not given a separate review. The rewritten guides were drafted by one AI and checked against the code by another. **No outside person has reviewed any of it.**

## Known problems

New in this list:

- A build with an AI's changes can read VitaForge's own folder, and the VitaSDK and Python folders it needs. Don't keep private files in them.
- A drafted game whose build settings hold a path with `..`, such as `ux0:data/name/../other`, can still write outside its own folder, and the draft notes do not point this out. Back up your Vita3K saves.

The [known problems in 0.8.0](RELEASE-0.8.0-PREVIEW.md#known-problems) still apply.

## Download

This release is source code only. It contains no Vita packages, game files or emulator.

VitaForge's own code is under the MIT License. The bundled ps-vita-porter code is also MIT and keeps its own notices. The bundled TinyXML code is under the zlib licence.
