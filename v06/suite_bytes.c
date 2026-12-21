#include <stdint.h>
#include <stdio.h>

int translated_probe(const uint32_t *, unsigned, uint32_t *);

static uint32_t reference(uint32_t mode, uint32_t a, uint32_t b) {
    switch (mode) {
    case 0: return a & 0xffffu;
    case 1: return b & 0xffffu;
    case 2: return a & 0xffffu;
    case 3: return (a & 0xffff0000u) | (b & 0xffffu);
    case 4: return (a & 0xffffff00u) | ((a >> 8) & 0xffu);
    case 5: return (a & 0xffff00ffu) | ((a & 0xffu) << 8);
    default: return 0;
    }
}

static unsigned failed, total;

static void run_case(uint32_t mode, uint32_t a, uint32_t b) {
    uint32_t values[3] = { mode, a, b };
    uint32_t expected = reference(mode, a, b);
    uint32_t actual = ~expected;
    int rc = translated_probe(values, 3, &actual);
    if (rc || actual != expected) {
        if (!failed)
            printf("First byte failure mode=%u a=%08x b=%08x rc=%d expected=%08x got=%08x\n",
                   mode, a, b, rc, expected, actual);
        ++failed;
    }
    ++total;
}

int main(void) {
    static const uint32_t edges[] = {
        0x00000000u, 0x00000001u, 0x000000ffu, 0x00000100u,
        0x0000ffffu, 0x12345678u, 0xdeadbeefu, 0x80000000u,
        0xffffffffu
    };
    printf("Vita byte-register extraction v0.6.1\n");

    for (unsigned pair = 0; pair < 65536; ++pair) {
        uint32_t a = (pair & 0xffffu) | 0xa5a50000u;
        uint32_t b = (pair & 0xffffu) | 0x5a5a0000u;
        for (uint32_t mode = 0; mode <= 5; ++mode)
            run_case(mode, a, b);
    }
    unsigned exhaustive = total;
    printf("Exhaustive low 16 bits: 65536 pairs x 6 modes = %u cases\n", exhaustive);

    for (unsigned i = 0; i < sizeof edges / sizeof *edges; ++i) {
        for (unsigned j = 0; j < sizeof edges / sizeof *edges; ++j) {
            for (uint32_t mode = 0; mode <= 5; ++mode)
                run_case(mode, edges[i], edges[j]);
        }
    }
    printf("Boundary/upper-bit cases: %u\n", total - exhaustive);
    printf("Passed %u / %u   Failed %u\n", total - failed, total, failed);
    printf("%s\n", failed ? "FAIL" : "PASS");
    return failed != 0;
}
