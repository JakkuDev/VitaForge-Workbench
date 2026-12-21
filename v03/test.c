#include <stdint.h>
#include <stdio.h>

unsigned probe(const unsigned *, unsigned);

int translated_probe(
    const uint32_t *, unsigned, uint32_t *
);

int main(void) {
    uint32_t values[64];
    uint32_t seed = 123456789u;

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
            printf("FAIL at test %u\n", t);
            printf("Expected: %08x\n", expected);
            printf("Got:      %08x\n", result);
            return 1;
        }
    }

    printf("PASS: All 4096 compiled-program tests\n");
    return 0;
}
