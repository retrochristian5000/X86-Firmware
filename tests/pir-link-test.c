// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../src/pir-link.h"

int main(void)
{
    for (unsigned dev = 1; dev < 32; dev++) {
        for (unsigned pin = 0; pin < 4; pin++) {
            unsigned link = 0x60 + ((dev + pin - 1) % 4);
            assert(piix_pir_link(dev, pin) == link);
            assert(piix_pir_link_router(dev, pin, 0) == link);
            assert(piix_pir_link_router(dev, pin, 1) ==
                   (pin == 3 ? 0x63 : link));
            for (unsigned child = 0; child < 32; child++)
                assert(piix_pir_link(dev, pin + child) ==
                       piix_pir_link(dev, (pin + child) % 4));
        }
        assert(piix_pir_root_slot(dev) == dev - 1);
    }
    for (unsigned dev = 0; dev < 32; dev++) {
        int expected = -1;
        const unsigned slots[] = { 7, 11, 15, 17, 19 };
        for (unsigned i = 0; i < sizeof(slots) / sizeof(slots[0]); i++)
            if (dev == slots[i])
                expected = i;
        assert(vs440fx_pir_slot(dev) == expected);
    }
    for (unsigned bdf = 0; bdf <= 0xffff; bdf++) {
        assert(piix_layout_router(bdf, 0) == (bdf == 8));
        assert(piix_layout_router(bdf, 1) == (bdf == 0x38));
    }
    for (unsigned off = 0; off <= 0xffff; off++) {
        assert(pir_offset_fits(off, 112, 0xffff) ==
               (off + 112 <= 0x10000));
        assert(pir_offset_fits(off, 6, 0xffff) ==
               (off + 6 <= 0x10000));
    }
    assert(pir_offset_fits(0xffffff90U, 112, 0xffffffffU));
    assert(!pir_offset_fits(0xffffff91U, 112, 0xffffffffU));
    assert(pir_offset_fits(0xffffffffU, 1, 0xffffffffU));
    assert(!pir_offset_fits(0xffffffffU, 2, 0xffffffffU));
    return 0;
}
