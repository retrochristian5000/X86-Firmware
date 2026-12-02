// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../src/fw/romfile-reloc.h"

int main(void)
{
    unsigned long long addr = 0;
    assert(romfile_reloc_address(0xf0000, 64, 63, 4, &addr));
    assert(addr == 0xf003f);
    assert(romfile_reloc_address(0xf0000, 64, 0, 8, &addr));
    assert(addr == 0xf0000);
    assert(!romfile_reloc_address(0xf0000, 64, 64, 4, &addr));
    assert(!romfile_reloc_address(0xf0000, 64, ~0ULL, 8, &addr));
    assert(!romfile_reloc_address(0xf0000, 64, 0, 2, &addr));
    assert(!romfile_reloc_address(0xffffffffU, 2, 1, 8, &addr));
    assert(addr == 0xf0000);
    assert(romfile_reloc_address(0xfffffffeU, 2, 1, 4, &addr));
    assert(addr == 0xffffffffU);
    assert(romfile_reloc_address(0xff, 2, 0, 1, &addr));
    assert(!romfile_reloc_address(0xff, 2, 1, 1, &addr));
    assert(romfile_reloc_address(0xffff, 2, 0, 2, &addr));
    assert(!romfile_reloc_address(0xffff, 2, 1, 2, &addr));
    for (unsigned int width = 0; width <= 9; width++)
        assert(romfile_reloc_address(0, 1, 0, width, &addr)
               == (width == 1 || width == 2 || width == 4 || width == 8));
    assert(romfile_reloc_span(64, 60, 4));
    assert(!romfile_reloc_span(64, 61, 4));
    assert(!romfile_reloc_span(64, ~0U, 4));
    assert(romfile_reloc_checksum(64, 16, 16, 8));
    assert(romfile_reloc_checksum(64, 23, 16, 8));
    assert(!romfile_reloc_checksum(64, 24, 16, 8));
    assert(!romfile_reloc_checksum(64, 15, 16, 8));
    assert(!romfile_reloc_checksum(64, 16, 16, 0));
    assert(!romfile_reloc_checksum(64, 63, 60, 8));
    assert(!romfile_reloc_checksum(~0U, ~0U, ~0U - 1, 4));
    return 0;
}
