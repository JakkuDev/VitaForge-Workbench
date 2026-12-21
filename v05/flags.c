/* Collect active input bits, ignoring reserved bits. */
unsigned flags_probe(const unsigned *values, unsigned count) {
    unsigned active = 0;
    for (unsigned i = 0; i < count; ++i)
        active |= values[i];
    return active & 0xf03f81c3u;
}
