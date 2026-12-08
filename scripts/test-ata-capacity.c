// SPDX-License-Identifier: LGPL-3.0-or-later
#include "hw/ata-capacity.h"

static void
set_capacity(unsigned short *id, unsigned long long sectors)
{
    for (unsigned int i = 0; i < 4; i++)
        id[100 + i] = sectors >> (16 * i);
}

int
main(void)
{
    unsigned short id[256] = { 0 };
    static const unsigned long long capacities[] = {
        1, 0xfffffffULL, 0x10000000ULL, 3906250000ULL,
        0xffffffffULL, 0x100000000ULL, 0x100000001ULL,
        0xffffffffffffULL,
    };
    id[60] = 0xffff;
    id[61] = 0x0fff;
    id[83] = 0x4400;
    for (unsigned int i = 0; i < sizeof(capacities) / sizeof(capacities[0]); i++) {
        set_capacity(id, capacities[i]);
        if (ata_identify_sectors(id) != capacities[i])
            return 1;
    }

    // Invalid capability markers and unusable extended capacities.
    set_capacity(id, 3906250000ULL);
    id[83] = 0x0400;
    if (ata_identify_sectors(id) != 0xfffffffULL)
        return 2;
    id[83] = 0xc400;
    if (ata_identify_sectors(id) != 0xfffffffULL)
        return 3;
    id[83] = 0x4000;
    if (ata_identify_sectors(id) != 0xfffffffULL)
        return 4;
    id[83] = 0x4400;
    set_capacity(id, 0);
    if (ata_identify_sectors(id) != 0xfffffffULL)
        return 5;
    set_capacity(id, 0x1000000000000ULL);
    if (ata_identify_sectors(id) != 0xfffffffULL)
        return 6;

    id[83] = 0;
    id[61] = 0xffff;
    if (ata_identify_sectors(id) != 0xfffffffULL)
        return 7;
    id[60] = 0x1234;
    id[61] = 1;
    if (ata_identify_sectors(id) != 0x11234ULL)
        return 8;
    return 0;
}
