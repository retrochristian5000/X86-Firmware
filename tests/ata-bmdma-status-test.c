// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/hw/ata-bmdma-status.h"

int main(void)
{
    for (unsigned status = 0; status < 256; status++) {
        unsigned value = ata_bmdma_ack_value(status);
        if ((value & 0x60) != (status & 0x60)
            || (value & 6) != 6 || (value & 0x99))
            return 1;
    }
    return 0;
}
