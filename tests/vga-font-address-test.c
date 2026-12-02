// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../vgasrc/vgafont-address.h"

int main(void)
{
    static const unsigned int bases[] = {
        0x0000, 0x4000, 0x8000, 0xc000,
        0x2000, 0x6000, 0xa000, 0xe000,
    };
    for (unsigned int block = 0; block < 8; block++) {
        assert(vga_font_offset(block, 0) == bases[block]);
        for (unsigned int glyph = 0; glyph < 256; glyph++) {
            unsigned int offset = vga_font_offset(block, glyph);
            assert(offset == bases[block] + glyph * 32);
            assert(offset + 31 < 0x10000);
            assert(vga_font_range_valid(glyph, 256 - glyph, 32));
            assert(!vga_font_range_valid(glyph, 257 - glyph, 32));
        }
    }
    assert(vga_font_offset(7, 255) == 0xffe0);
    assert(vga_font_range_valid(0, 256, 16));
    assert(vga_font_range_valid(0, 0, 16));
    assert(!vga_font_range_valid(256, 1, 16));
    assert(!vga_font_range_valid(0, 256, 0));
    assert(!vga_font_range_valid(0, 256, 33));
    assert(!vga_font_range_valid(0, 65535, 16));
    return 0;
}
