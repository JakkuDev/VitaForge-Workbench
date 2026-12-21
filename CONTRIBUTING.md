# Contributing to VitaForge

Fork [VitaForge-Workbench](https://github.com/JakkuDev/VitaForge-Workbench). The public `release/0.6.1-rc2` branch is the starting point for the current source prerelease. Base your topic branch and pull request on that branch until the maintainer announces a new contributor baseline. Replace YOUR-GITHUB-LOGIN with your GitHub login.

```sh
git clone https://github.com/YOUR-GITHUB-LOGIN/VitaForge-Workbench.git
cd VitaForge-Workbench
git remote add upstream https://github.com/JakkuDev/VitaForge-Workbench.git
git fetch upstream release/0.6.1-rc2
git switch -c my-change upstream/release/0.6.1-rc2
```

Choose a component and follow its public setup guide. Host and desktop tests run without a PS Vita. The Core packaging step needs VitaSDK and its public samples checkout.

- [Core setup and tests](v06/README.md)
- [Desktop setup and tests](vitaforge/README.md)
- [Small Licar-derived translation example](examples/licar-friction/README.md)

## Before opening a pull request

- Describe the intended behavior and acceptance criteria before changing a translator instruction, guest input format or snapshot operation.
- Use synthetic inputs or redistributable source fixtures. Record provenance for imported code and retain its notices.
- Run the component's tests. The core uses `./v06/test.sh`; the desktop uses `python vitaforge/check.py`. Record the first failure and totals. For runtime evidence, identify native host, Vita3K or physical Vita, and give the exact revision and package hash.
- Request independent review from someone other than the implementer. Include the test evidence, relevant paths and any known gaps. Keep development and QA worktrees separate.
- Keep credentials, project snapshots, personal paths, build output and commercial game material out of submissions.

Use the issue templates for public, non-sensitive reproductions. Use the [security policy](SECURITY.md) for sensitive security details. Follow the repository's publication and licensing decisions before distributing artifacts.

## First contributions

- Reproduce the [Licar example](examples/licar-friction/README.md) on another supported Linux or WSL setup and document any setup differences alongside the tool versions.
- Add a synthetic Desktop report or VPK metadata fixture that exercises a documented boundary. Include the expected result and a focused test.
- Check the desktop workflow with a keyboard and report a focus, label, or navigation issue that can be reproduced using synthetic fixtures.
