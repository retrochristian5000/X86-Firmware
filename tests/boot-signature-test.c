// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/boot-signature.h"
#include "../src/std/disk.h"

_Static_assert(sizeof(struct partition_s) == 16, "MBR partition size");
_Static_assert(sizeof(struct mbr_s) == 512, "MBR sector size");
_Static_assert(__builtin_offsetof(struct mbr_s, diskseg) == 0x1b8,
               "MBR disk signature offset");
_Static_assert(__builtin_offsetof(struct mbr_s, partitions) == 0x1be,
               "MBR partition table offset");
_Static_assert(__builtin_offsetof(struct mbr_s, signature) == 0x1fe,
               "MBR boot signature offset");

#define CHECK(x) do { if (!(x)) __builtin_trap(); } while (0)

int main(void)
{
    for (unsigned flag = 0; flag < 256; flag++) {
        int check = boot_cmos_check_floppy_sig(flag);
        CHECK(check == ((flag % 2) == 0));
        for (unsigned drive = 0; drive < 256; drive++) {
            int expected = drive >= 128 || (flag % 2) == 0;
            CHECK(boot_disk_requires_signature(drive, check) == expected);
        }
    }
    return 0;
}
