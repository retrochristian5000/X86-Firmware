// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ROMFILE_RELOC_H
#define __ROMFILE_RELOC_H

static inline int
romfile_reloc_span(unsigned int size, unsigned int offset, unsigned int len)
{
    return offset <= size && len <= size - offset;
}

static inline int
romfile_reloc_address(unsigned int base, unsigned int size,
                      unsigned long long offset, unsigned int width,
                      unsigned long long *result)
{
    // All loaded files are addressed in SeaBIOS's 32-bit flat space.
    if (offset >= size || offset > 0xffffffffU - base)
        return 0;
    unsigned int addr = base + (unsigned int)offset;
    switch (width) {
    case 1: if (addr > 0xffU) return 0; break;
    case 2: if (addr > 0xffffU) return 0; break;
    case 4: case 8: break;
    default: return 0;
    }
    *result = addr;
    return 1;
}

static inline int
romfile_reloc_checksum(unsigned int size, unsigned int offset,
                       unsigned int start, unsigned int len)
{
    return romfile_reloc_span(size, start, len)
        && offset >= start && offset - start < len;
}

#endif
