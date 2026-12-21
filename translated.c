#include <stdint.h>
uint32_t translated_probe(uint32_t arg) {
    uint32_t eax = 0;
    eax = arg;
    eax *= (uint32_t)(7);
    eax += (uint32_t)(19);
    eax ^= 0x13579bdfu;
    return eax;
}
