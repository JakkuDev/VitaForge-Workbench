
#include <stdint.h>
#include <string.h>

static unsigned char memory[4096];
static int fault;
static int zf, cf, sf, of;

static inline uint32_t read32(uint32_t a) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return 0;
    }
    return (uint32_t)memory[a]
        | ((uint32_t)memory[a+1] << 8)
        | ((uint32_t)memory[a+2] << 16)
        | ((uint32_t)memory[a+3] << 24);
}

static inline uint32_t read8(uint32_t a) {
    if (a > sizeof(memory) - 1) {
        fault = 1;
        return 0;
    }
    return (uint32_t)memory[a];
}

static inline void write32(uint32_t a, uint32_t v) {
    if (a > sizeof(memory) - 4) {
        fault = 1;
        return;
    }
    for (unsigned i = 0; i < 4; i++)
        memory[a+i] = v >> (8*i);
}

static inline void push32(uint32_t *sp, uint32_t value) {
    uint32_t next = *sp - 4u;
    write32(next, value);
    if (!fault) *sp = next;
}

static inline void update_cmp(uint32_t v1, uint32_t v2) {
    uint32_t res = v1 - v2;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = (v1 < v2);
    of = ((v1 ^ v2) & (v1 ^ res) & 0x80000000u) != 0;
}

static inline void update_cmp_8(uint32_t v1, uint32_t v2) {
    uint32_t a = v1 & 0xffu;
    uint32_t b = v2 & 0xffu;
    uint32_t res = (a - b) & 0xffu;
    zf = (res == 0);
    sf = ((res & 0x80u) != 0);
    cf = (a < b);
    of = (((a ^ b) & (a ^ res) & 0x80u) != 0);
}

static inline void update_test(uint32_t v1, uint32_t v2) {
    uint32_t res = v1 & v2;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = 0;
    of = 0;
}

static inline void update_test_8(uint32_t v1, uint32_t v2) {
    uint32_t res = (v1 & 0xffu) & (v2 & 0xffu);
    zf = (res == 0);
    sf = ((res & 0x80u) != 0);
    cf = 0;
    of = 0;
}

static inline void update_sub(uint32_t *r, uint32_t v) {
    uint32_t v1 = *r;
    uint32_t res = v1 - v;
    *r = res;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = (v1 < v);
    of = ((v1 ^ v) & (v1 ^ res) & 0x80000000u) != 0;
}

static inline void update_add(uint32_t *r, uint32_t v) {
    uint32_t v1 = *r;
    uint32_t res = v1 + v;
    *r = res;
    zf = (res == 0);
    sf = ((int32_t)res < 0);
    cf = (res < v1);
    of = (~(v1 ^ v) & (v1 ^ res) & 0x80000000u) != 0;
}

int translated_probe(
    const uint32_t *values,
    unsigned count,
    uint32_t *result
) {
    uint32_t eax=0, ebx=0, ecx=0, edx=0;
    uint32_t esi=0, edi=0, ebp=0, esp=3840;
    uint32_t target=0;
    zf = 0; cf = 0; sf = 0; of = 0;

    if (count > 64 || !result || (count && !values)) return 1;

    memset(memory, 0, sizeof(memory));
    fault = 0;

    for (unsigned i=0; i<count; i++)
        write32(256+i*4, values[i]);

    write32(esp, 0xffffffffu);
    write32(esp+4, 256);
    write32(esp+8, count);

    goto L_30;
L_0:
    eax = (uint32_t)(eax + eax * 2u + (1));
    if (fault) return 1;
L_4:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    goto dispatch_return;
    if (fault) return 1;
L_5:
    ;
    if (fault) return 1;
L_d:
    ;
    if (fault) return 1;
L_10:
    update_cmp(edx, eax);
    if (fault) return 1;
L_12:
    if (!cf) goto L_20;
    if (fault) return 1;
L_14:
    update_sub(&eax, edx);
    if (fault) return 1;
L_16:
    goto L_0;
    if (fault) return 1;
L_18:
    ;
    if (fault) return 1;
L_20:
    update_sub(&edx, eax);
    if (fault) return 1;
L_22:
    eax = edx;
    if (fault) return 1;
L_24:
    push32(&esp, 41u);
    if (fault) return 1;
    goto L_0;
    if (fault) return 1;
L_29:
    update_add(&eax, 2u);
    if (fault) return 1;
L_2c:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    goto dispatch_return;
    if (fault) return 1;
L_2d:
    ;
    if (fault) return 1;
L_30:
    push32(&esp, edi);
    if (fault) return 1;
L_31:
    push32(&esp, esi);
    if (fault) return 1;
L_32:
    push32(&esp, ebx);
    if (fault) return 1;
L_33:
    esi = read32((uint32_t)(esp + 0 * 1u + (20)));
    if (fault) return 1;
L_37:
    edi = read32((uint32_t)(esp + 0 * 1u + (16)));
    if (fault) return 1;
L_3b:
    update_test(esi, esi);
    if (fault) return 1;
L_3d:
    if (zf) goto L_80;
    if (fault) return 1;
L_3f:
    ecx ^= ecx;
    zf = (ecx == 0); sf = ((int32_t)ecx < 0); cf = 0; of = 0;
    if (fault) return 1;
L_41:
    ebx ^= ebx;
    zf = (ebx == 0); sf = ((int32_t)ebx < 0); cf = 0; of = 0;
    if (fault) return 1;
L_43:
    goto L_58;
    if (fault) return 1;
L_45:
    ;
    if (fault) return 1;
L_48:
    edx = ecx;
    if (fault) return 1;
L_4a:
    update_add(&ecx, 1u);
    if (fault) return 1;
L_4d:
    push32(&esp, 82u);
    if (fault) return 1;
    goto L_10;
    if (fault) return 1;
L_52:
    update_add(&ebx, eax);
    if (fault) return 1;
L_54:
    update_cmp(esi, ecx);
    if (fault) return 1;
L_56:
    if (zf) goto L_71;
    if (fault) return 1;
L_58:
    eax = read32((uint32_t)(edi + ecx * 4u + (0)));
    if (fault) return 1;
L_5b:
    update_test_8((eax & 0xffu), 1u);
    if (fault) return 1;
L_5d:
    if (zf) goto L_48;
    if (fault) return 1;
L_5f:
    edx = eax;
    if (fault) return 1;
L_61:
    eax = ecx;
    if (fault) return 1;
L_63:
    update_add(&ecx, 1u);
    if (fault) return 1;
L_66:
    push32(&esp, 107u);
    if (fault) return 1;
    goto L_10;
    if (fault) return 1;
L_6b:
    ebx ^= eax;
    zf = (ebx == 0); sf = ((int32_t)ebx < 0); cf = 0; of = 0;
    if (fault) return 1;
L_6d:
    update_cmp(esi, ecx);
    if (fault) return 1;
L_6f:
    if (!zf) goto L_58;
    if (fault) return 1;
L_71:
    eax = ebx;
    if (fault) return 1;
L_73:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    ebx = target;
    if (fault) return 1;
L_74:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    esi = target;
    if (fault) return 1;
L_75:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    edi = target;
    if (fault) return 1;
L_76:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    goto dispatch_return;
    if (fault) return 1;
L_77:
    ;
    if (fault) return 1;
L_7f:
    ;
    if (fault) return 1;
L_80:
    ebx ^= ebx;
    zf = (ebx == 0); sf = ((int32_t)ebx < 0); cf = 0; of = 0;
    if (fault) return 1;
L_82:
    eax = ebx;
    if (fault) return 1;
L_84:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    ebx = target;
    if (fault) return 1;
L_85:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    esi = target;
    if (fault) return 1;
L_86:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    edi = target;
    if (fault) return 1;
L_87:
    target = read32(esp);
    if (fault) return 1;
    esp += 4;
    goto dispatch_return;
    if (fault) return 1;
    return 1;
dispatch_return:
    if (fault) return 1;
    switch(target) {
    case 0xffffffffu: *result=eax; return 0;
    case 41u: goto L_29;
    case 82u: goto L_52;
    case 107u: goto L_6b;
    default: return 1;
    }
}
