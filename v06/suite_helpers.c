#include <stdint.h>
#include <stdio.h>
#include "build-vita/translated.c"
#include "native_x86.h"

static unsigned failed, total;

static unsigned pack_flags(unsigned cf_v, unsigned zf_v, unsigned sf_v, unsigned of_v) {
    return (cf_v ? 1u : 0u) | (zf_v ? 2u : 0u) |
           (sf_v ? 4u : 0u) | (of_v ? 8u : 0u);
}

static unsigned translated_flags(void) {
    return pack_flags(cf, zf, sf, of);
}

static void check_case(const char *op, uint32_t a, uint32_t b,
                       int check_result, uint32_t exp_res, uint32_t got_res,
                       unsigned exp_flags, unsigned got_flags) {
    if ((check_result && exp_res != got_res) || exp_flags != got_flags) {
        if (!failed)
            printf("First helper failure %s a=%08x b=%08x exp_res=%08x got_res=%08x exp_flags=%x got_flags=%x\n",
                   op, a, b, exp_res, got_res, exp_flags, got_flags);
        ++failed;
    }
    ++total;
}

static void check_pair(uint32_t a, uint32_t b) {
    uint8_t ncf, nzf, nsf, nof;
    uint32_t exp_res, got_res;
    unsigned exp_flags;

    exp_res = native_add(a, b, &ncf, &nzf, &nsf, &nof);
    exp_flags = pack_flags(ncf, nzf, nsf, nof);
    got_res = a;
    update_add(&got_res, b);
    check_case("add", a, b, 1, exp_res, got_res, exp_flags, translated_flags());

    exp_res = native_sub(a, b, &ncf, &nzf, &nsf, &nof);
    exp_flags = pack_flags(ncf, nzf, nsf, nof);
    got_res = a;
    update_sub(&got_res, b);
    check_case("sub", a, b, 1, exp_res, got_res, exp_flags, translated_flags());

    native_cmp(a, b, &ncf, &nzf, &nsf, &nof);
    exp_flags = pack_flags(ncf, nzf, nsf, nof);
    update_cmp(a, b);
    check_case("cmp", a, b, 0, 0, 0, exp_flags, translated_flags());

    native_test(a, b, &ncf, &nzf, &nsf, &nof);
    exp_flags = pack_flags(ncf, nzf, nsf, nof);
    update_test(a, b);
    check_case("test", a, b, 0, 0, 0, exp_flags, translated_flags());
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
    unsigned pairs = 0;

    printf("Vita arithmetic helper flags v0.6.1\n");
    for (unsigned i = 0; i < sizeof edges / sizeof *edges; ++i) {
        for (unsigned j = 0; j < sizeof edges / sizeof *edges; ++j) {
            check_pair(edges[i], edges[j]);
            ++pairs;
        }
    }

    uint32_t seed = 0x12345678u;
    for (unsigned i = 0; i < 4096; ++i) {
        seed = seed * 1664525u + 1013904223u;
        uint32_t a = seed;
        seed = seed * 1664525u + 1013904223u;
        check_pair(a, seed);
        ++pairs;
    }

    unsigned total32 = total;
    printf("32-bit helper: %u pairs x 4 operations = %u cases\n", pairs, total32);

    for (unsigned a = 0; a < 256; ++a) {
        for (unsigned b = 0; b < 256; ++b) {
            uint8_t ncf, nzf, nsf, nof;
            uint32_t a_hi = a | 0x12345600u;
            uint32_t b_hi = b | 0xabcdef00u;
            unsigned exp_flags;

            native_cmp8((uint8_t)a, (uint8_t)b, &ncf, &nzf, &nsf, &nof);
            exp_flags = pack_flags(ncf, nzf, nsf, nof);
            update_cmp_8(a_hi, b_hi);
            check_case("cmp8", a, b, 0, 0, 0, exp_flags, translated_flags());

            native_test8((uint8_t)a, (uint8_t)b, &ncf, &nzf, &nsf, &nof);
            exp_flags = pack_flags(ncf, nzf, nsf, nof);
            update_test_8(a_hi, b_hi);
            check_case("test8", a, b, 0, 0, 0, exp_flags, translated_flags());
        }
    }

    printf("8-bit helper: 65536 pairs x 2 operations = %u cases\n", total - total32);
    printf("Passed %u / %u   Failed %u\n", total - failed, total, failed);
    printf("%s\n", failed ? "FAIL" : "PASS");
    return failed != 0;
}
