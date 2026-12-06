// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/hw/ata-prd.h"

int main(void)
{
    static const struct {
        unsigned int dest, bytes, table;
        int expected;
    } cases[] = {
        { 0x20000, 512, 0x10ff8, 1 },
        { 0x20000, 512, 0x10ffc, 0 },
        { 0x2ff00, 512, 0x10ff0, 2 },
        { 0x2ff00, 512, 0x10ff8, 0 },
        { 0x20000, 65536, 0x10000, 1 },
        { 0x20001, 512, 0x10000, 0 },
        { 0x20000, 513, 0x10000, 0 },
        { 0xffffff00u, 512, 0x10000, 0 },
        { 0x10000, 512, 0x10000, 0 },
        { 0x20000, 512, 0x10002, 0 },
        { 0x20000, 0, 0x10000, 0 },
        { 0x20000, 16u * 65536, 0x10f80, 16 },
        { 0x20000, 16u * 65536, 0x10f84, 0 },
    };
    for (unsigned int i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        if (ata_dma_prd_count(cases[i].dest, cases[i].bytes,
                              cases[i].table) != cases[i].expected)
            return 1;
    }
    return 0;
}
