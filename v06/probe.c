__attribute__((noinline))
static unsigned helper_c(unsigned x) {
    return x * 3u + 1u;
}

__attribute__((noinline))
static unsigned helper_b(unsigned x, unsigned y) {
    if (x > y) {
        return helper_c(x - y);
    } else {
        return helper_c(y - x) + 2u;
    }
}

unsigned probe(const unsigned *values, unsigned count) {
    unsigned result = 0;
    for (unsigned i = 0; i < count; i++) {
        unsigned v = values[i];
        if ((v & 1u) == 0) {
            result += helper_b(v, i);
        } else {
            result ^= helper_b(i, v);
        }
    }
    return result;
}
