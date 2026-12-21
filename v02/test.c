#include <stdint.h>
#include <stdio.h>

uint32_t translated_probe(uint32_t arg);

int main(void) {
    for (uint32_t i = 0; i < 10000; i++) {
        uint32_t expected = i * (i + 1) / 2;

        if (translated_probe(i) != expected) {
            printf("FAIL at %u\n", i);
            return 1;
        }
    }

    printf("PASS: All 10000 loop tests successful\n");
    return 0;
}
