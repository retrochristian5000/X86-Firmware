// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ATA_PRD_H
#define __ATA_PRD_H

#define ATA_PRD_MAX 16

// Validate the entire transfer before writing any descriptors. PIIX PRDs
// describe even byte counts at even addresses and cannot cross 64KiB.
// The table itself must be DWORD aligned and contained in one 4KiB page (conservative for PIIX3).
static inline int
ata_dma_prd_count(unsigned int dest, unsigned int bytes, unsigned int table)
{
    if (!bytes || (dest & 1) || (bytes & 1) ||
        bytes > ATA_PRD_MAX * 0x10000u ||
        bytes - 1 > 0xffffffffu - dest || (table & 3))
        return 0;

    unsigned int last = dest + bytes - 1;
    unsigned int entries = (last >> 16) - (dest >> 16) + 1;
    if (entries > ATA_PRD_MAX)
        return 0;
    unsigned int tablebytes = entries * 8u;
    if (tablebytes > 0x1000u - (table & 0xfff) ||
        tablebytes - 1 > 0xffffffffu - table)
        return 0;
    // DMA must not overwrite its descriptors (or use them as payload).
    if (dest <= table + tablebytes - 1 && table <= last)
        return 0;
    return entries;
}

#endif
