// SPDX-License-Identifier: GPL-2.0-or-later
#include <assert.h>
#include "../vgasrc/clext-pci.h"

int main(void)
{
    for (unsigned int cr27 = 0; cr27 < 256; cr27++) {
        assert(!!cirrus_gd5446_identity_matches(0xb8, cr27)
               == ((cr27 & 0xfc) == 0xb8));
        assert(!!cirrus_gd5446_identity_matches(0xa8, cr27)
               == ((cr27 & 0xfc) != 0xb8));
    }
    return 0;
}
