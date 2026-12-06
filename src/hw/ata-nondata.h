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
        return 1;
    default:
        return 0;
    }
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

#endif
