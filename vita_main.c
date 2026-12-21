#include <stdint.h>
#include <psp2/kernel/threadmgr.h>
#include "debugScreen.h"

uint32_t translated_probe(uint32_t arg);

int main(void) {
    psvDebugScreenInit();

    psvDebugScreenPrintf("Vita Recompilation Test v0.1\n\n");

    uint32_t x = 123456789u;
    int failed = 0;

    for (int i = 0; i < 10000; i++) {
        x = x * 1664525u + 1013904223u;

        uint32_t expected =
            (x * 7u + 19u) ^ 0x13579bdfu;

        if (translated_probe(x) != expected) {
            failed++;
        }
    }

    psvDebugScreenPrintf("Tests completed: 10000\n");
    psvDebugScreenPrintf("Passed: %d\n", 10000 - failed);
    psvDebugScreenPrintf("Failed: %d\n\n", failed);

    if (failed == 0) {
        psvDebugScreenPrintf("SUCCESS!\n");
        psvDebugScreenPrintf("Native ARM execution verified.\n");
    } else {
        psvDebugScreenPrintf("TEST FAILED\n");
    }

    while (1) {
        sceKernelDelayThread(1000000);
    }

    return 0;
}
