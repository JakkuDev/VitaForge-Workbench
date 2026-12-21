__attribute__((noinline))
static unsigned mix(unsigned x, unsigned y)
{
    return (x * 7u + y) ^ 0x13579bdfu;
}

unsigned probe(const unsigned *values, unsigned count)
{
    unsigned result = 0;

    for (unsigned i = 0; i < count; i++) {
        result += mix(values[i], i);
    }

    return result;
}
