// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/boot-signature.h"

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
