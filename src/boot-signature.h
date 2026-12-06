// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __BOOT_SIGNATURE_H
#define __BOOT_SIGNATURE_H

#include "types.h"

// CMOS 38h bit 0 is the floppy-only boot signature bypass.
static inline int
boot_cmos_check_floppy_sig(u8 bootflag1)
{
    return !(bootflag1 & 1);
}

// BIOS disk numbers with bit 7 set are hard disks, never floppy drives.
static inline int
boot_disk_requires_signature(u8 bootdrv, int check_floppy_sig)
{
    return (bootdrv & 0x80) || check_floppy_sig;
}

#endif
