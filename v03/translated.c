
#include <stdint.h>
#include <string.h>

static unsigned char memory[4096];
static int fault;

static uint32_t read32(uint32_t a) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return 0;
    }
    return (uint32_t)memory[a]
        | ((uint32_t)memory[a+1] << 8)
        | ((uint32_t)memory[a+2] << 16)
        | ((uint32_t)memory[a+3] << 24);
}

static void write32(uint32_t a, uint32_t v) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return;
    }
    for (unsigned i = 0; i < 4; i++)
        memory[a+i] = v >> (8*i);
}

int translated_probe(
    const uint32_t *values,
    unsigned count,
    uint32_t *result
) {
    uint32_t eax=0, ebx=0, ecx=0, edx=0;
    uint32_t esi=0, edi=0, ebp=0, esp=3840;
    uint32_t target=0;
    int zf=0;

    if (count > 64) return 1;

    memset(memory, 0, sizeof(memory));
    fault = 0;

    for (unsigned i=0; i<count; i++)
        write32(256+i*4, values[i]);

    write32(esp, 0xffffffffu);
    write32(esp+4, 256);
    write32(esp+8, count);

    goto L_20;
L_0:
    ecx = eax;
    if (fault) return 1;
L_2:
    eax = (uint32_t)(0 + eax * 8u + (0));
    if (fault) return 1;
L_9:
    eax -= ecx;
    zf = (eax == 0);
    if (fault) return 1;
L_b:
    eax += edx;
    zf = (eax == 0);
    if (fault) return 1;
L_d:
    eax ^= 324508639u;
    zf = (eax == 0);
    if (fault) return 1;
L_12:
    target = read32(esp);
    esp += 4;
    goto dispatch_return;
    if (fault) return 1;
L_13:
    esi = (uint32_t)(esi + 0 * 1u + (0));
    if (fault) return 1;
L_1b:
    esi = (uint32_t)(esi + 0 * 1u + (0));
    if (fault) return 1;
L_20:
    esp -= 4;
    write32(esp, edi);
    if (fault) return 1;
L_21:
    esp -= 4;
    write32(esp, esi);
    if (fault) return 1;
L_22:
    esp -= 4;
    write32(esp, ebx);
    if (fault) return 1;
L_23:
    esi = read32((uint32_t)(esp + 0 * 1u + (20)));
    if (fault) return 1;
L_27:
    edi = read32((uint32_t)(esp + 0 * 1u + (16)));
    if (fault) return 1;
L_2b:
    zf = ((esi & esi) == 0);
    if (fault) return 1;
L_2d:
    if (zf) goto L_50;
    if (fault) return 1;
L_2f:
    edx ^= edx;
    zf = (edx == 0);
    if (fault) return 1;
L_31:
    ebx ^= ebx;
    zf = (ebx == 0);
    if (fault) return 1;
L_33:
    esi = (uint32_t)(esi + 0 * 1u + (0));
    if (fault) return 1;
L_38:
    eax = read32((uint32_t)(edi + edx * 4u + (0)));
    if (fault) return 1;
L_3b:
    esp -= 4;
    write32(esp, 64u);
    if (fault) return 1;
    goto L_0;
    if (fault) return 1;
L_40:
    edx += 1u;
    zf = (edx == 0);
    if (fault) return 1;
L_43:
    ebx += eax;
    zf = (ebx == 0);
    if (fault) return 1;
L_45:
    zf = (esi == edx);
    if (fault) return 1;
L_47:
    if (!zf) goto L_38;
    if (fault) return 1;
L_49:
    eax = ebx;
    if (fault) return 1;
L_4b:
    ebx = read32(esp);
    esp += 4;
    if (fault) return 1;
L_4c:
    esi = read32(esp);
    esp += 4;
    if (fault) return 1;
L_4d:
    edi = read32(esp);
    esp += 4;
    if (fault) return 1;
L_4e:
    target = read32(esp);
    esp += 4;
    goto dispatch_return;
    if (fault) return 1;
L_4f:
    ;
    if (fault) return 1;
L_50:
    ebx ^= ebx;
    zf = (ebx == 0);
    if (fault) return 1;
L_52:
    eax = ebx;
    if (fault) return 1;
L_54:
    ebx = read32(esp);
    esp += 4;
    if (fault) return 1;
L_55:
    esi = read32(esp);
    esp += 4;
    if (fault) return 1;
L_56:
    edi = read32(esp);
    esp += 4;
    if (fault) return 1;
L_57:
    target = read32(esp);
    esp += 4;
    goto dispatch_return;
    if (fault) return 1;
    return 1;
dispatch_return:
    if (fault) return 1;
    switch(target) {
    case 0xffffffffu: *result=eax; return 0;
    case 64u: goto L_40;
    default: return 1;
    }
}
