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

// VGA character-map selector order is not linear in memory.
static inline unsigned int
vga_font_offset(unsigned int block, unsigned int glyph)
{
    return ((block & 3) << 14) + ((block & 4) << 11) + glyph * 32;
}

#endif
