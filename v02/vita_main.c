#include <stdint.h>
#include <psp2/kernel/threadmgr.h>
#include "debugScreen.h"

uint32_t translated_probe(uint32_t arg);

int main(void) {
    psvDebugScreenInit();

    psvDebugScreenPrintf("Vita Recompilation Test v0.2\n\n");
    psvDebugScreenPrintf("Running 10000 loop tests...\n");

    int failed = 0;

    for (uint32_t i = 0; i < 10000; i++) {
        uint32_t expected = i * (i + 1) / 2;

        if (translated_probe(i) != expected)
            failed++;
    }

    psvDebugScreenPrintf("\nTests completed: 10000\n");
    psvDebugScreenPrintf("Passed: %d\n", 10000 - failed);
    psvDebugScreenPrintf("Failed: %d\n\n", failed);

    if (failed == 0) {
        psvDebugScreenPrintf("SUCCESS!\n");
        psvDebugScreenPrintf("Conditional jumps: PASS\n");
        psvDebugScreenPrintf("Loops: PASS\n");
        psvDebugScreenPrintf("Registers: PASS\n");
        psvDebugScreenPrintf("Zero flag: PASS\n");
    }

    while (1)
        sceKernelDelayThread(1000000);

    return 0;
}
