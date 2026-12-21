#ifndef NATIVE_X86_H
#define NATIVE_X86_H

/* Host-only native x86 reference helpers for differential tests. */
#include <stdint.h>

#define NATIVE_BINOP(name, insn) \
static inline uint32_t name(uint32_t a, uint32_t b, uint8_t *cf, uint8_t *zf, uint8_t *sf, uint8_t *of) { \
    uint32_t res = a; \
    __asm__ volatile( \
        insn " %5, %0\n\t" \
        "setc %1\n\t" \
        "setz %2\n\t" \
        "sets %3\n\t" \
        "seto %4\n\t" \
        : "+&a"(res), "=m"(*cf), "=m"(*zf), "=m"(*sf), "=m"(*of) \
        : "r"(b) \
        : "cc"); \
    return res; \
}

NATIVE_BINOP(native_add, "addl")
NATIVE_BINOP(native_sub, "subl")
NATIVE_BINOP(native_and, "andl")
NATIVE_BINOP(native_or, "orl")
NATIVE_BINOP(native_xor, "xorl")

#define NATIVE_FLAGOP(name, insn) \
static inline void name(uint32_t a, uint32_t b, uint8_t *cf, uint8_t *zf, uint8_t *sf, uint8_t *of) { \
    __asm__ volatile( \
        insn " %5, %4\n\t" \
        "setc %0\n\t" \
        "setz %1\n\t" \
        "sets %2\n\t" \
        "seto %3\n\t" \
        : "=m"(*cf), "=m"(*zf), "=m"(*sf), "=m"(*of) \
        : "r"(a), "r"(b) \
        : "cc"); \
}

NATIVE_FLAGOP(native_cmp, "cmpl")
NATIVE_FLAGOP(native_test, "testl")

#define NATIVE_FLAGOP8(name, insn) \
static inline void name(uint8_t a, uint8_t b, uint8_t *cf, uint8_t *zf, uint8_t *sf, uint8_t *of) { \
    __asm__ volatile( \
        insn " %5, %4\n\t" \
        "setc %0\n\t" \
        "setz %1\n\t" \
        "sets %2\n\t" \
        "seto %3\n\t" \
        : "=m"(*cf), "=m"(*zf), "=m"(*sf), "=m"(*of) \
        : "q"(a), "q"(b) \
        : "cc"); \
}

NATIVE_FLAGOP8(native_cmp8, "cmpb")
NATIVE_FLAGOP8(native_test8, "testb")

static inline uint32_t native_branch_mask(uint8_t cf, uint8_t zf, uint8_t sf, uint8_t of) {
    uint32_t mask = 0;
    if (zf) mask |= 1u << 0;              /* JE  */
    if (!zf) mask |= 1u << 1;             /* JNE */
    if (cf) mask |= 1u << 2;              /* JB  */
    if (!cf) mask |= 1u << 3;             /* JAE */
    if (!cf && !zf) mask |= 1u << 4;      /* JA  */
    if (cf || zf) mask |= 1u << 5;        /* JBE */
    if (sf != of) mask |= 1u << 6;        /* JL  */
    if (sf == of) mask |= 1u << 7;        /* JGE */
    if (sf == of && !zf) mask |= 1u << 8; /* JG  */
    if (sf != of || zf) mask |= 1u << 9;  /* JLE */
    return mask;
}

#endif
