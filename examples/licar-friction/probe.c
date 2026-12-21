/* Longitudinal friction policy adapted from Licar racing.h, upstream CC0 1.0. */
#include <stdint.h>

enum { FORWARD = 0x01, REVERSE = 0x04, STAND_MULTIPLIER = 32 };

uint32_t probe(const uint32_t *values, unsigned count)
{
    if (count != 2)
        return UINT32_MAX;
    const uint32_t input = values[0];
    const int32_t motion = (int32_t)values[1];
    if (!(input & (FORWARD | REVERSE)))
        return STAND_MULTIPLIER;
    if (((input & FORWARD) && motion == -1) || ((input & REVERSE) && motion == 1))
        return 2 * STAND_MULTIPLIER;
    return 1;
}
