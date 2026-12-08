// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ATA_CAPACITY_H
#define __ATA_CAPACITY_H

// IDENTIFY returns host-order 16-bit words, least significant word first.
static inline unsigned long long
ata_identify_sectors(const unsigned short *id)
{
    unsigned long long sectors;

    // Word 83 is valid only with bits 15:14 equal to 01.
    if ((id[83] & 0xc400) == 0x4400) {
        sectors = (unsigned long long)id[100]
            | (unsigned long long)id[101] << 16
            | (unsigned long long)id[102] << 32
            | (unsigned long long)id[103] << 48;
        if (sectors && sectors <= 0xffffffffffffULL)
            return sectors;
    }

    // Without usable LBA48 capacity, never advertise beyond LBA28.
    sectors = (unsigned long long)id[60]
        | (unsigned long long)id[61] << 16;
    return sectors > 0xfffffffULL ? 0xfffffffULL : sectors;
}

#endif
