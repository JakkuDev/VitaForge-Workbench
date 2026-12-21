# Contributing to VitaForge

Use the v0.6 branch for the core probe and `vitaforge-ui` for desktop P0.1. Start by reading the component's status and build guide. Keep changes scoped and preserve earlier probe versions as references.

- Describe the intended behavior and acceptance criteria before changing a translator instruction, guest input format or snapshot operation.
- Use synthetic inputs or redistributable source fixtures. Record provenance for imported code and retain its notices.
- Run the component's tests. The core uses `./v06/test.sh`; the desktop uses `python vitaforge/check.py`. Record the first failure and totals. For runtime evidence, identify native host, Vita3K or physical Vita, and give the exact revision and package hash.
- Request independent review from someone other than the implementer. Include the test evidence, relevant paths and any known gaps. Keep development and QA worktrees separate.
- Keep credentials, project snapshots, personal paths, build output and commercial game material out of submissions.

Use the issue templates for public, non-sensitive reproductions. Ask the maintainer for a private reporting channel before sharing sensitive security details. Follow the repository's publication and licensing decisions before distributing artifacts.
