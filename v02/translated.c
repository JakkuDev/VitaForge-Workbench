#include <stdint.h>
uint32_t translated_probe(uint32_t arg) {
    uint32_t eax = 0, edx = 0;
    int zf = 0;
    eax = arg;
    edx = 0; zf = 1;
    zf = (eax == 0);
    if (zf) goto L15;
L10:
    edx += eax; zf = (edx == 0);
    eax--; zf = (eax == 0);
    if (!zf) goto L10;
L15:
    eax = edx;
    return eax;
}
