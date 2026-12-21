#include <stdint.h>
#include <stdio.h>

uint32_t probe(const uint32_t *values, unsigned count);
int translated_probe(const uint32_t *values, unsigned count, uint32_t *result);

/* Original Licar decision uses signed speed directly. */
static uint32_t reference(uint32_t input, int32_t speed)
{
    if (!(input & (0x01 | 0x04)))
        return 32;
    if (((input & 0x01) && speed < 0) || ((input & 0x04) && speed > 0))
        return 64;
    return 1;
}

int main(void)
{
    const int32_t speeds[] = {INT32_MIN, -1000, -5, -1, 0, 1, 5, 1000, INT32_MAX};
    unsigned checks = 0;
    for (uint32_t input = 0; input < 16; ++input) {
        for (unsigned i = 0; i < sizeof(speeds) / sizeof(speeds[0]); ++i) {
            const int32_t speed = speeds[i];
            const uint32_t args[] = {input, (speed > 0) - (speed < 0)};
            const uint32_t expected = reference(input, speed);
            uint32_t result;
            if (probe(args, 2) != expected ||
                translated_probe(args, 2, &result) || result != expected) {
                fprintf(stderr, "Licar friction mismatch for input %u and speed %d\n",
                        (unsigned)input, (int)speed);
                return 1;
            }
            ++checks;
        }
    }
    printf("Licar longitudinal friction: %u checks passed\n", checks);
    return 0;
}
