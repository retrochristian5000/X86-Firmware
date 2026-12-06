// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/hw/ata-nondata.h"

int main(void)
{
    for (unsigned cmd = 0; cmd < 256; cmd++) {
        int expected = cmd == 0x24 || cmd == 0x25 || cmd == 0x34
            || cmd == 0x35 || cmd == 0x42;
        if (ata_is_lba48_command(cmd) != expected)
            return 1;
    }
    for (int status = -1; status < 256; status++) {
        int expected = status < 0 ? status :
            (status & 0x21) ? -4 : (status & 0x88) ? -5 : 0;
        if (ata_nondata_result(status) != expected)
            return 2;
    }
    return 0;
}
