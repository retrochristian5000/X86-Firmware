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
    for (unsigned int height = 1; height <= 32; height++) {
        for (unsigned int count = 1; count <= 256; count++) {
            unsigned int last = 0x10000 - count * height;
            assert(vga_font_source_valid(last, count, height));
            assert(!vga_font_source_valid(last + 1, count, height));
        }
    }
    assert(!vga_font_source_valid(0, 1, 0));
    assert(!vga_font_source_valid(0, 1, 33));
    assert(!vga_font_source_valid(0, 1, 256));
    assert(!vga_font_source_valid(0x10000, 0, 16));
    assert(vga_font_source_valid(0xffff, 1, 1));
    assert(vga_font_rows(0, 0) == 0);
    assert(vga_font_rows(0, 1) == 1);
    assert(vga_font_rows(0, 255) == 255);
    assert(vga_font_rows(0, 256) == 0);
    assert(vga_font_rows(1, 0) == 14);
    assert(vga_font_rows(2, 0) == 25);
    assert(vga_font_rows(3, 0) == 43);
    for (unsigned int selector = 4; selector <= 255; selector++)
        assert(!vga_font_rows(selector, 25));
    return 0;
}
