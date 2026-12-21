#include <stdio.h>
#include <stdint.h>

uint32_t translated_probe(uint32_t arg);

int main(void) {
    uint32_t x = 123456789u;

    for (int i = 0; i < 10000; i++) {
        x = x * 1664525u + 1013904223u;

        uint32_t expected =
            (x * 7u + 19u) ^ 0x13579bdfu;

        if (translated_probe(x) != expected) {
            printf("FAIL at test %d\n", i);
            return 1;
        }
    }

    printf("PASS: All 10000 tests successful\n");
    return 0;
}
