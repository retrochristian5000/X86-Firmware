// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ATA_BMDMA_STATUS_H
#define __ATA_BMDMA_STATUS_H

// PIIX/PIIX3 BMISTA (Intel 82371SB section 2.7.2):
// Preserve software-controlled DMA capability bits 6:5,
// acknowledge W1C interrupt/error bits 2:1, omit RO/reserved bits.
static inline unsigned char
ata_bmdma_ack_value(unsigned char status)
{
    return (status & 0x60) | 0x06;
}

// Do not replace a live PRD table or change the direction of a started engine.
static inline int
ata_bmdma_idle(unsigned char command, unsigned char status)
{
    return !(command & 1) && !(status & 1);
}

// BDA 40:7Bh bit 5 indicates a guest Virtual DMA Services provider.
// Without VDS locking/translation, a linear buffer is not a DMA address.
// A busy engine takes precedence over a PIO fallback.
static inline int
ata_bmdma_guest_preflight(unsigned char command, unsigned char status,
                         unsigned char dma_flags)
{
    if (!ata_bmdma_idle(command, status))
        return -2;
    return (dma_flags & 0x20) ? -1 : 0;
}

// Both primary and secondary eight-byte register banks must fit I/O space.
static inline int
ata_bmdma_base_valid(unsigned int base)
{
    return base && base <= 0xfff0 && !(base & 15);
}

#endif
