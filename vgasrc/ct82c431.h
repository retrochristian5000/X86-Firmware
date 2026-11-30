// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef CT82C431_H
#define CT82C431_H

// IBM EGA graphics-controller interface, indices 00h through 08h.
enum {
    CT82C431_GC_INDEX = 0x3ce,
    CT82C431_GC_DATA = 0x3cf,
    CT82C431_GC_MODE = 5,
    CT82C431_GC_COUNT = 9,
};

// EGA has write modes 0-2; mode 3 belongs to VGA.
static inline int
ct82c431_gc_valid(unsigned int index, unsigned int value)
{
    return index < CT82C431_GC_COUNT && value <= 0xff
        && (index != CT82C431_GC_MODE || (value & 3) != 3);
}

// Accept a complete caller-supplied image; never read write-only registers.
// Validate the whole image before issuing any port writes.
static inline int
ct82c431_gc_program(const unsigned char image[CT82C431_GC_COUNT],
                    void (*write_port)(unsigned int, unsigned int))
{
    unsigned int i;
    if (!image || !write_port)
        return -1;
    for (i = 0; i < CT82C431_GC_COUNT; i++)
        if (!ct82c431_gc_valid(i, image[i]))
            return -1;
    for (i = 0; i < CT82C431_GC_COUNT; i++) {
        write_port(CT82C431_GC_INDEX, i);
        write_port(CT82C431_GC_DATA, image[i]);
    }
    return 0;
}

#endif
