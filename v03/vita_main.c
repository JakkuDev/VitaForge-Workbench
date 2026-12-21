#include <stdint.h>
#include <psp2/kernel/threadmgr.h>
#include "debugScreen.h"

unsigned probe(const unsigned *, unsigned);

int translated_probe(
    const uint32_t *, unsigned, uint32_t *
);

int main(void) {
    psvDebugScreenInit();

    psvDebugScreenPrintf("Vita Recompilation Test v0.3\n\n");
    psvDebugScreenPrintf("Running 4096 compiled-program tests...\n");

    uint32_t values[64];
    uint32_t seed = 123456789u;
    unsigned failed = 0;

    for (unsigned t = 0; t < 4096; t++) {
        unsigned count = t % 65;

        for (unsigned i = 0; i < count; i++) {
            seed = seed * 1664525u + 1013904223u;
            values[i] = seed;
        }

        uint32_t result = 0;
        uint32_t expected = probe(values, count);

        if (translated_probe(values, count, &result)
            || result != expected) {
            failed++;
        }
    }

    psvDebugScreenPrintf("\nTests completed: 4096\n");
    psvDebugScreenPrintf("Passed: %u\n", 4096-failed);
    psvDebugScreenPrintf("Failed: %u\n\n", failed);

    if (!failed) {
        psvDebugScreenPrintf("SUCCESS!\n");
        psvDebugScreenPrintf("Compiler-generated code: PASS\n");
        psvDebugScreenPrintf("Function calls: PASS\n");
        psvDebugScreenPrintf("Stack management: PASS\n");
        psvDebugScreenPrintf("Guest memory: PASS\n");
        psvDebugScreenPrintf("Indexed memory access: PASS\n");
    }

    while (1)
        sceKernelDelayThread(1000000);

    return 0;
}
