// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/hw/ata-nondata.h"

int main(void)
{
    for (unsigned cmd = 0; cmd < 256; cmd++) {
        int expected = cmd == 0x24 || cmd == 0x25 || cmd == 0x34
            || cmd == 0x35 || cmd == 0x42 || cmd == 0xea;
        if (ata_is_lba48_command(cmd) != expected)
            return 1;
    }
    for (int status = -1; status < 256; status++) {
        int expected = status < 0 ? status :
            (status & 0x21) ? -4 : (status & 0x88) ? -5 : 0;
        if (ata_nondata_result(status) != expected)
            return 2;
    }
    for (unsigned low = 0; low < 256; low++) {
        for (unsigned high = 0; high < 256; high++) {
            int expected = low == 0x4f && high == 0xc2 ? 0 :
                low == 0xf4 && high == 0x2c ? 1 : -1;
            if (ata_smart_status(low, high) != expected)
                return 3;
        }
    }
    if (!ata_smart_enabled(1, 0x4000, 1, 0x4000)
        || ata_smart_enabled(1, 0x4000, 0, 0x4000)
        || ata_smart_enabled(0, 0x4000, 1, 0x4000)
        || ata_smart_enabled(0xffff, 0xffff, 0xffff, 0xffff)
        || ata_smart_enabled(1, 0x4000, 1, 0))
        return 4;
    for (unsigned word = 0; word < 65536; word++) {
        unsigned expected = 0;
        if ((word >> 14) == 1) {
            if ((word & (1u << 13)) && (word & (1u << 10)))
                expected = 0xea;
            else if (word & (1u << 12))
                expected = 0xe7;
        }
        if (ata_flush_command(word) != expected)
            return 5;
    }
    return 0;
}
