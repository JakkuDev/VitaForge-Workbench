# VitaForge roadmap

1. **v0.6.1 correctness.** Native 32-bit and 64-bit suites and the exact Vita3K package have passed. Obtain independent QA. Track physical hardware separately. Keep the source baseline and regression fixtures reproducible.
2. **Desktop P0.1 stability.** Native Windows tests and the scripted lifecycle and recovery smoke have passed. Obtain independent QA. Begin P1 only after this gate passes.
3. **Experimental public release.** Complete the publication checklist and obtain maintainer approval for licensing and visibility.
4. **Licar reference port.** Confirm upstream provenance, run a desktop reference and build the same source for ARM/Vita. Compare deterministic replay state on fixed inputs. Measure native performance and identify isolated routines suitable for the x86 translation pipeline.
5. **Next translation milestone.** Use a measured workload to select further instruction, relocation and runtime work. Maintain the accepted-input and verification evidence alongside each improvement.

## Licar reference evidence

At upstream revision 3fc1f3e48d0a1b1d6f159d61b3e2784734e1b7c7, the original SDL2 desktop frontend reached LC1 and the racing state. A separate native Vita frontend reached LC1 in Vita3K. The upstream replay passed six game-state checkpoints on both x86 host ABIs and native ARM in Vita3K. VitaForge translated the i386 branch-form version of an upstream interpolation helper, which matched all 81 boundary pairs per tested host or Vita target. The replay hex decoder exposed unsupported sign extension and conditional move instructions.

Keep further Licar work focused on audio, controls and replay persistence, and record sustained gameplay performance and physical Vita results separately.
