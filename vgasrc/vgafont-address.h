// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef VGAFONT_ADDRESS_H
#define VGAFONT_ADDRESS_H

// Eight 8 KiB font blocks, each holding 256 32-byte glyph slots.
static inline int
vga_font_range_valid(unsigned int start, unsigned int count,
                     unsigned int height)
{
    return height && height <= 32 && start < 256 && count <= 256 - start;
}

// A font table is addressed through one 16-bit segment.
static inline int
vga_font_source_valid(unsigned int offset, unsigned int count,
                      unsigned int height)
{
    return offset <= 0xffff && height && height <= 32
        && count <= (0x10000U - offset) / height;
}

// Resolve valid row counts without wrapping zero to 256.
static inline unsigned int
vga_font_rows(unsigned int selector, unsigned int rows)
{
    switch (selector) {
    case 0: return rows <= 255 ? rows : 0;
    case 1: return 14;
    case 2: return 25;
    case 3: return 43;
    default: return 0;
    }
}

// VGA character-map selector order is not linear in memory.
static inline unsigned int
vga_font_offset(unsigned int block, unsigned int glyph)
{
    return ((block & 3) << 14) + ((block & 4) << 11) + glyph * 32;
}

#endif
