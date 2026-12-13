// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __CDROM_BOOT_RANGE_H
#define __CDROM_BOOT_RANGE_H

// Initial image must not overwrite the active bootstrap stack, EBDA or ROM.
static inline int
cdrom_boot_range_valid(unsigned int segment, unsigned int sectors,
                       unsigned int conventional_kib)
{
    if (segment > 0xffffU || !sectors || sectors > 0xffffU)
        return 0;
    unsigned int start = segment << 4;
    unsigned int limit = conventional_kib < 640U ? conventional_kib * 1024U
                                                : 0xa0000U;
    return start >= 0x7c00U && start < limit
        && sectors * 512U <= limit - start;
}

#endif
