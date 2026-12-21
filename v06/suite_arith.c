#include <stdint.h>
#include <stdio.h>
#include "native_x86.h"

int translated_probe(const uint32_t *, unsigned, uint32_t *);

#define WRAPPER_BINOP(op) \
static uint32_t op##_result(uint32_t a, uint32_t b) { \
    uint8_t cf, zf, sf, of; \
    return native_##op(a, b, &cf, &zf, &sf, &of); \
} \
static uint32_t op##_mask(uint32_t a, uint32_t b) { \
    uint8_t cf, zf, sf, of; \
    native_##op(a, b, &cf, &zf, &sf, &of); \
    return native_branch_mask(cf, zf, sf, of); \
}

#define WRAPPER_FLAGOP(op) \
static uint32_t op##_mask(uint32_t a, uint32_t b) { \
    uint8_t cf, zf, sf, of; \
    native_##op(a, b, &cf, &zf, &sf, &of); \
    return native_branch_mask(cf, zf, sf, of); \
}

WRAPPER_BINOP(add)
WRAPPER_BINOP(sub)
WRAPPER_BINOP(and)
WRAPPER_BINOP(or)
WRAPPER_BINOP(xor)
WRAPPER_FLAGOP(cmp)
WRAPPER_FLAGOP(test)

static uint32_t expected_result(uint32_t mode, uint32_t a, uint32_t b) {
    switch (mode) {
    case 0: return add_result(a, b);
    case 1: return sub_result(a, b);
    case 2: return and_result(a, b);
    case 3: return or_result(a, b);
    case 4: return xor_result(a, b);
    case 20: return add_result(a, 0x7fffffffu);
    case 21: return sub_result(a, 0xffffffffu);
    case 22: return and_result(a, 0xffff0000u);
    case 23: return or_result(a, 0x80000000u);
    case 24: return xor_result(a, 0xffffffffu);
    default: return 0;
    }
}

static uint32_t expected_mask(uint32_t mode, uint32_t a, uint32_t b) {
    switch (mode) {
    case 8: return add_mask(a, b);
    case 9: return sub_mask(a, b);
    case 10: return cmp_mask(a, b);
    case 11: return test_mask(a, b);
    case 12: return and_mask(a, b);
    case 13: return or_mask(a, b);
    case 14: return xor_mask(a, b);
    case 25: return cmp_mask(a, 0x7fffffffu);
    case 26: return test_mask(a, 0x80000000u);
    case 27: return add_mask(a, 0xffffffffu);
    case 28: return sub_mask(a, 0x80000000u);
    case 29: return and_mask(a, 0xffff0000u);
    default: return 0;
    }
}

static unsigned failed, total;

static void run_case(uint32_t mode, uint32_t a, uint32_t b, int is_mask) {
    uint32_t values[3] = { mode, a, b };
    uint32_t expected = is_mask ? expected_mask(mode, a, b)
                                : expected_result(mode, a, b);
    uint32_t actual = ~expected;
    int rc = translated_probe(values, 3, &actual);
    if (rc || actual != expected) {
        if (!failed)
            printf("First arithmetic failure mode=%u a=%08x b=%08x rc=%d expected=%08x got=%08x\n",
                   mode, a, b, rc, expected, actual);
        ++failed;
    }
    ++total;
}

int main(void) {
    static const uint32_t edges[] = {
        0x00000000u, 0x00000001u, 0x00000002u, 0x0000007fu,
        0x00000080u, 0x000000ffu, 0x00000100u, 0x0000ffffu,
        0x00010000u, 0x3fffffffu, 0x40000000u, 0x55555555u,
        0x7ffffffeu, 0x7fffffffu, 0x80000000u, 0x80000001u,
        0xaaaaaaaau, 0xc0000000u, 0xffffff00u, 0xfffffffeu,
        0xffffffffu, 0xdeadbeefu, 0x12345678u, 0x01010101u
    };
    printf("Vita 32-bit arithmetic differential v0.6.1\n");

    unsigned pairs = 0;
    for (unsigned i = 0; i < sizeof edges / sizeof *edges; ++i) {
        for (unsigned j = 0; j < sizeof edges / sizeof *edges; ++j) {
            uint32_t a = edges[i], b = edges[j];
            for (uint32_t mode = 0; mode <= 4; ++mode)
                run_case(mode, a, b, 0);
            for (uint32_t mode = 8; mode <= 14; ++mode)
                run_case(mode, a, b, 1);
            ++pairs;
        }
    }

    uint32_t seed = 0x9e3779b9u;
    for (unsigned i = 0; i < 2048; ++i) {
        seed = seed * 1664525u + 1013904223u;
        uint32_t a = seed;
        seed = seed * 1664525u + 1013904223u;
        uint32_t b = seed;
        for (uint32_t mode = 0; mode <= 4; ++mode)
            run_case(mode, a, b, 0);
        for (uint32_t mode = 8; mode <= 14; ++mode)
            run_case(mode, a, b, 1);
        ++pairs;
    }
    unsigned pair_cases = total;
    printf("Register/memory: %u pairs x 12 modes = %u cases\n", pairs, pair_cases);

    unsigned values = 0;
    for (unsigned i = 0; i < sizeof edges / sizeof *edges; ++i) {
        for (uint32_t mode = 20; mode <= 24; ++mode)
            run_case(mode, edges[i], 0, 0);
        for (uint32_t mode = 25; mode <= 29; ++mode)
            run_case(mode, edges[i], 0, 1);
        ++values;
    }
    for (unsigned i = 0; i < 1024; ++i) {
        seed = seed * 1664525u + 1013904223u;
        for (uint32_t mode = 20; mode <= 24; ++mode)
            run_case(mode, seed, 0, 0);
        for (uint32_t mode = 25; mode <= 29; ++mode)
            run_case(mode, seed, 0, 1);
        ++values;
    }
    printf("Immediate: %u values x 10 modes = %u cases\n", values, total - pair_cases);
    printf("Passed %u / %u   Failed %u\n", total - failed, total, failed);
    printf("%s\n", failed ? "FAIL" : "PASS");
    return failed != 0;
}
