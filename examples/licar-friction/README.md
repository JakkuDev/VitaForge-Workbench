# Licar longitudinal-friction probe

This example translates the decision that selects ordinary, standstill, or opposing-pedal braking friction. The game computes the direction of travel before passing it to the probe. Native code still applies the selected multiplier to the material-adjusted value.

Follow the [Core setup](../../v06/README.md) to install the Python requirements and host GCC multilib support. From the repository root, run:

```sh
./examples/licar-friction/test.sh
```

The script builds a trusted i386 ELF object and generates C with the checked-in v0.6.1 translator. It runs 144 comparisons on each host ABI against Licar's signed-speed conditions. GCC 13.3 accepted 35/35 sites in this standalone build. The playable port wraps the logic slightly differently and its corresponding section has 36 sites.

This calculation is adapted from `racing.h` in Licar by Miloslav Číž (drummyfish), pinned at `3fc1f3e48d0a1b1d6f159d61b3e2784734e1b7c7`. The original Licar material is [CC0 1.0](CC0-1.0.txt). [Licar upstream](https://git.coom.tech/drummyfish/Licar).
