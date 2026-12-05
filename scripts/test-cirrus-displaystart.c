// SPDX-License-Identifier: GPL-2.0-or-later
#include <assert.h>
#include <limits.h>
#include "../vgasrc/clext-address.h"

int main(void)
{
    const unsigned int mib = 1024 * 1024;
    for (unsigned int memory = mib; memory <= 4 * mib; memory *= 2) {
        // 640x480x8 with a 1024-byte virtual scanline.
        unsigned int last = memory - 480 * 1024 + 384;
        assert(cirrus_displaystart_fits(last, 384, 1024, 640, 480, memory));
        assert(!cirrus_displaystart_fits(last + 4, 388, 1024, 640, 480, memory));
        assert(!cirrus_displaystart_fits(last + 1024, 384, 1024, 640, 480, memory));
        assert(!cirrus_displaystart_fits(memory, 0, 1024, 640, 480, memory));
        assert(!cirrus_displaystart_fits(1, 1, 1024, 640, 480, memory));
        assert(!cirrus_displaystart_fits(0, 1024, 1024, 640, 480, memory));
    }
    // 24-bit pixels: four pixels occupy twelve bytes.
    assert(cirrus_displaystart_fits(12, 12, 2048, 1920, 480, 4 * mib));
    assert(!cirrus_displaystart_fits(3, 3, 2048, 1920, 480, 4 * mib));
    assert(!cirrus_displaystart_fits(0, 0, 0, 640, 480, mib));
    assert(!cirrus_displaystart_fits(0, 0, 1024, 640, UINT_MAX, mib));
    assert(!cirrus_displaystart_fits(0, 0, 1024, 640, 0, mib));
    return 0;
}
