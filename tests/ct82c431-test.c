// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../vgasrc/ct82c431.h"

static unsigned int count;
static unsigned int ports[18], values[18];

static void record(unsigned int port, unsigned int value)
{
    assert(count < 18);
    ports[count] = port;
    values[count++] = value;
}

int main(void)
{
    unsigned char image[CT82C431_GC_COUNT] = {
        0, 0, 0, 0, 0, 0, 5, 15, 255,
    };
    unsigned int i, value;

    for (i = 0; i < CT82C431_GC_COUNT; i++)
        for (value = 0; value < 256; value++)
            assert(ct82c431_gc_valid(i, value) ==
                   (i != CT82C431_GC_MODE || (value & 3) != 3));
    assert(!ct82c431_gc_valid(9, 0));
    assert(!ct82c431_gc_valid(0, 256));
    assert(ct82c431_gc_program(0, record) == -1);
    assert(ct82c431_gc_program(image, 0) == -1);
    image[5] = 3;
    assert(ct82c431_gc_program(image, record) == -1);
    assert(count == 0);
    image[5] = 2;
    assert(ct82c431_gc_program(image, record) == 0);
    assert(count == 18);
    for (i = 0; i < CT82C431_GC_COUNT; i++) {
        assert(ports[2 * i] == 0x3ce && values[2 * i] == i);
        assert(ports[2 * i + 1] == 0x3cf && values[2 * i + 1] == image[i]);
    }
    return 0;
}
