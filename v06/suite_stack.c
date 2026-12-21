#include <stdint.h>
#include <stdio.h>

int translated_probe(const uint32_t *, unsigned, uint32_t *);
#ifdef __i386__
uint32_t probe(const uint32_t *, unsigned);
#endif

int main(void) {
    const uint32_t inputs[11] = {0};
    const uint32_t untouched = 0xdeadbeef;
    const struct { unsigned count; int status; uint32_t result; } cases[] = {
        {1, 0, 0}, {2, 0, 0}, {3, 0, 0}, {4, 0, 3},
        {5, 1, untouched}, {6, 1, untouched}, {7, 1, untouched},
        {8, 1, untouched}, {9, 1, untouched}, {10, 0, 42}, {11, 1, untouched},
        {1, 0, 0},  /* A previous memory fault must not leak into the next call. */
    };
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; ++i) {
        uint32_t result = untouched;
        int status = translated_probe(inputs, cases[i].count, &result);
        uint32_t expected = cases[i].result;
#ifdef __i386__
        if (i < 4) expected = probe(inputs, cases[i].count);
#endif
        if (status != cases[i].status || result != expected) {
            fprintf(stderr, "stack case %u: status %d, result %08x, expected %d/%08x\n",
                    i, status, result, cases[i].status, expected);
            return 1;
        }
    }
    uint32_t result = untouched;
    if (translated_probe(NULL, 1, &result) != 1 || result != untouched
            || translated_probe(inputs, 1, NULL) != 1) {
        fputs("invalid host buffer check failed\n", stderr);
        return 1;
    }
    printf("Stack and memory: %zu checks passed\n", sizeof cases / sizeof cases[0] + 2);
    return 0;
}
