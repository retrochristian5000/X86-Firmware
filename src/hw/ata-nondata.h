// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ATA_NONDATA_H
#define __ATA_NONDATA_H

#include "ata.h"

static inline int
ata_is_lba48_command(unsigned char command)
{
    switch (command) {
    case ATA_CMD_READ_SECTORS_EXT:
    case ATA_CMD_WRITE_SECTORS_EXT:
    case ATA_CMD_READ_DMA_EXT:
    case ATA_CMD_WRITE_DMA_EXT:
    case ATA_CMD_READ_VERIFY_SECTORS_EXT:
    case ATA_CMD_FLUSH_CACHE_EXT:
        return 1;
    default:
        return 0;
    }
}

// Word 83 advertises cache flush and 48-bit addressing support.
static inline unsigned char
ata_flush_command(unsigned short word83)
{
    if ((word83 & 0xc000) != 0x4000)
        return 0;
    if ((word83 & 0x2400) == 0x2400)
        return ATA_CMD_FLUSH_CACHE_EXT;
    if (word83 & 0x1000)
        return ATA_CMD_FLUSH_CACHE;
    return 0;
}

static inline int
ata_nondata_result(int status)
{
    if (status < 0)
        return status;
    if (status & (ATA_CB_STAT_ERR | ATA_CB_STAT_DF))
        return -4;
    if (status & (ATA_CB_STAT_DRQ | ATA_CB_STAT_BSY))
        return -5;
    return 0;
}

/* IDENTIFY words 83 and 87 mark command-set support/enabled validity. */
static inline int
ata_smart_enabled(unsigned short support, unsigned short valid_support,
                  unsigned short enabled, unsigned short valid_enabled)
{
    return (valid_support & 0xc000) == 0x4000
        && (valid_enabled & 0xc000) == 0x4000
        && (support & enabled & 1);
}

/* Return 0 for healthy, 1 for threshold exceeded, -1 for unknown. */
static inline int
ata_smart_status(unsigned char low, unsigned char high)
{
    if (low == 0x4f && high == 0xc2)
        return 0;
    if (low == 0xf4 && high == 0x2c)
        return 1;
    return -1;
}

#endif
