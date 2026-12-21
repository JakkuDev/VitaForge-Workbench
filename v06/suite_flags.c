#include <stdint.h>
#include <stdio.h>
#ifdef ON_VITA
#include <psp2/kernel/threadmgr.h>
#include "debugScreen.h"
#define logline psvDebugScreenPrintf
#else
#define logline printf
#endif

int translated_probe(const uint32_t *, unsigned, uint32_t *);

/* Expected mask for fixtures/flag8.s, one bit per conditional jump. */
static uint32_t reference(const uint32_t *values, unsigned count) {
    uint32_t result = 0;
    for (unsigned i = 0; i < count; ++i) {
        unsigned a = values[i] & 0xffu;
        unsigned b = (values[i] >> 8) & 0xffu;
        int sa = (a & 0x80u) ? (int)a - 256 : (int)a;
        int sb = (b & 0x80u) ? (int)b - 256 : (int)b;
        unsigned t = a & b;
        unsigned m = a & 0x80u;

        if (a > b) result |= 1u << 0;
        if (a >= b) result |= 1u << 1;
        if (a < b) result |= 1u << 2;
        if (a <= b) result |= 1u << 3;
        if (a == b) result |= 1u << 4;
        if (a != b) result |= 1u << 5;
        if (sa > sb) result |= 1u << 6;
        if (sa >= sb) result |= 1u << 7;
        if (sa < sb) result |= 1u << 8;
        if (sa <= sb) result |= 1u << 9;

        if (t == 0) result |= 1u << 10;
        if (t != 0) result |= 1u << 11;
        if ((t & 0x80u) != 0) result |= 1u << 12; /* JL: SF set */
        if ((t & 0x80u) == 0) result |= 1u << 13; /* JGE: SF clear */

        if (m == 0) result |= 1u << 14;
        if (m != 0) result |= 1u << 15;
        if ((m & 0x80u) != 0) result |= 1u << 16; /* JL: SF set */
        if ((m & 0x80u) == 0) result |= 1u << 17; /* JGE: SF clear */
    }
    return result;
}

int main(void) {
#ifdef ON_VITA
    psvDebugScreenInit();
#endif
    logline("Vita 8-bit CMP/TEST flags v0.6.1\n");
    uint32_t data[64] = {0};
    unsigned failed = 0, total = 0;

    for (unsigned pair = 0; pair < 65536; ++pair) {
        uint32_t value = (pair & 0xffu) | ((pair >> 8) << 8) | 0xa5a50000u;
        uint32_t expected = reference(&value, 1);
        uint32_t actual = ~expected;
        int rc = translated_probe(&value, 1, &actual);
        if (rc || expected != actual) {
            if (!failed) logline("First failure pair=%u rc=%d expected=%08x got=%08x\n",
                                 pair, rc, expected, actual);
            ++failed;
        }
        ++total;
    }

    uint32_t out = 123;
    if (!translated_probe(data, 65, &out) || out != 123) {
        logline("Invalid count check failed for 65\n");
        ++failed;
    }
    ++total;

    logline("65536 individual byte-pair comparisons + 1 invalid length\n");
    logline("Passed %u / %u   Failed %u\n", total - failed, total, failed);
    logline("%s\n", failed ? "FAIL" : "PASS");
#ifdef ON_VITA
    for (;;) sceKernelDelayThread(1000000);
#endif
    return failed != 0;
}
