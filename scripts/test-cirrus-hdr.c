// SPDX-License-Identifier: GPL-2.0-or-later
#include <assert.h>
#include "../vgasrc/clext-hdr.h"

int main(void)
{
    for (unsigned int hdr = 0; hdr < 256; hdr++) {
        assert(cirrus_mode_hdr(hdr, 1) == hdr);
        assert(cirrus_mode_hdr(hdr, 0) == (hdr == 0xf0 ? 0xe0 : hdr));
    }
    assert(cirrus_mode_clear_word(0, 0) == 0);
    assert(cirrus_mode_clear_word(0, 1) == 0);
    assert(cirrus_mode_clear_word(1, 0) == 0xffff);
    assert(cirrus_mode_clear_word(1, 1) == 0x7fff);
    return 0;
}
