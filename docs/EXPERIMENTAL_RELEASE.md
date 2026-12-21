# Experimental release checklist

- [ ] Run the full native 32-bit and 64-bit verification suites from a clean tree.
- [ ] Build the candidate with the recorded VitaSDK and samples revisions. Compare generated C and VPK hashes between independent build directories.
- [ ] Install and execute the exact candidate VPK in Vita3K. Record title ID, emulator version, package hash and screen result. Document physical hardware status separately.
- [ ] Smoke test desktop project creation, inspections, cancel, timeout, recovery and all report exports on native Windows.
- [ ] Obtain independent regression review for the core and desktop revisions.
- [ ] Verify effective publication branches and remote refs.
- [ ] Review tracked source, history and release artifacts for credentials, local data and redistributability.
- [ ] Confirm third-party source and binary notices, including the VitaSDK sample code linked into any distributed VPK.
- [ ] Approve the first-party licence and principal copyright information.
- [ ] Verify public README links, dependency pins, compatibility statements and known gaps.
- [ ] Obtain maintainer approval before changing repository visibility or publishing a release.
