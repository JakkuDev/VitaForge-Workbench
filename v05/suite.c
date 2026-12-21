#include <stdint.h>
#include <stdio.h>
#ifdef ON_VITA
#include <psp2/kernel/threadmgr.h>
#include "debugScreen.h"
#define logline psvDebugScreenPrintf
#else
#define logline printf
#endif

unsigned probe(const unsigned *, unsigned);
int translated_probe(const uint32_t *, unsigned, uint32_t *);

unsigned flags_probe(const unsigned *, unsigned);
int translated_flags(const uint32_t *, unsigned, uint32_t *);

static int run(const char *name,
               unsigned (*reference)(const unsigned *,unsigned),
               int (*translated)(const uint32_t *,unsigned,uint32_t *)) {
    logline("%s\n",name);
    uint32_t data[64] = {0}, seed = 123456789u;
    unsigned failed = 0, total = 0;
    for (unsigned t = 0; t < 16384; ++t) {
        unsigned n = t % 65;
        for (unsigned i = 0; i < n; ++i) {
            seed = seed * 1664525u + 1013904223u;
            data[i] = seed;
            // Keep the first 4096 cases identical to v0.3.
            if (t >= 4096 && t < 4096 + 5*65) {
                switch ((t-4096)/65) {
                case 0: data[i] = 0; break;
                case 1: data[i] = UINT32_MAX; break;
                case 2: data[i] = 1u << (i%32); break;
                case 3: data[i] = i%2 ? 0xaaaaaaaa : 0x55555555; break;
                case 4: data[i] = 0x80000000u-i; break;
                }
            }
        }
        unsigned expected = reference(data,n);
        uint32_t actual = ~expected;
        int rc = translated(data,n,&actual);
        if (rc || expected != actual) {
            if (!failed) logline("First failure t=%u n=%u rc=%d expected=%08x got=%08x\n",
                                 t,n,rc,expected,actual);
            ++failed;
        }
        ++total;
    }
    unsigned invalid[] = {65, 66, 255, 65535, UINT32_MAX};
    for (unsigned i=0; i<sizeof invalid/sizeof *invalid; ++i) {
        uint32_t out = 123;
        if (!translated(data,invalid[i],&out) || out != 123) {
            logline("Invalid count check failed for %u\n",invalid[i]);
            ++failed;
        }
        ++total;
    }
    logline("16384 comparisons + 5 invalid lengths\n");
    logline("Passed %u / %u   Failed %u\n",total-failed,total,failed);
    logline("%s\n",failed ? "FAIL" : "PASS");
    return failed != 0;
}

int main(void) {
#ifdef ON_VITA
    psvDebugScreenInit();
#endif
    logline("Vita Recompilation Test v0.5\n");
    int result = run("Arithmetic", probe, translated_probe);
    result |= run("Input flags", flags_probe, translated_flags);
    logline("Overall %s\n",result ? "FAIL" : "PASS");
#ifdef ON_VITA
    for (;;) sceKernelDelayThread(1000000);
#endif
    return result;
}
