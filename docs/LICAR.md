# Licar hybrid demonstration

Licar is a racing game by Miloslav Číž (drummyfish). The PS Vita reference compiles the original game logic and software renderer for ARM. The hybrid uses the same frontend and replaces five scalar decisions in the racing loop with C generated from i386 machine code by VitaForge v0.6.1.

![LCTINY1 racing in the Licar hybrid on Vita3K](../assets/licar-hybrid-racing.png)

Captured from Vita3K while playing the hybrid. A separate live traction check recorded 11 braking selections, 44 forward selections, and 41 reverse selections with zero translation faults.

| Translated game function | Accepted sites | Calls in the deterministic replay |
| --- | ---: | ---: |
| Drift entry and exit | 51/51 | 1,112 |
| Lateral steering friction | 15/15 | 3,263 |
| Longitudinal friction and braking | 36/36 | 1,112 |
| Rear-wheel drive direction | 33/33 | 1,064 |
| Speed-dependent steering coefficient | 15/15 | 334 |

The host tests passed 52,659 differential checks each on native 32-bit and 64-bit x86. The native and hybrid LCTINY1 replay agreed on trace `16d8ee57` over 2,119 steps and passed six state checkpoints. The hybrid replay reported zero translation faults. The scripted Vita3K race created a new recording, and a separate emulator launch reopened it. The translated code selects the inputs and coefficients for wheel response. The solver, material scaling, vector force application, rendering and audio use the native port.

The [buildable longitudinal-friction example](../examples/licar-friction/README.md) exercises the same braking decision with the source in this repository. The screenshots document a separate local Vita port build. The complete port source, VPKs and game asset files are outside this source candidate. The screenshot depicts upstream Licar gameplay and assets, declared CC0 by the author.

The prototype handles a controlled subset of i386 ELF and a scalar probe calling convention. Wider game translation needs more arithmetic forms, relocations and runtime integration. Physical Vita stability, performance and audio quality remain open. [Licar upstream](https://git.coom.tech/drummyfish/Licar).
