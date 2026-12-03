// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __PS2_POLL_H
#define __PS2_POLL_H

// Caller supplies the port, timer and delay primitives from ps2port.c.
#define I8042_CTL_TIMEOUT 10000
#define I8042_POLL_USEC 50
#define I8042_TIMEOUT_MS 500

static inline int
i8042_poll_ready(int read)
{
    u32 end = timer_calc(I8042_TIMEOUT_MS);
    for (int i = 0; i < I8042_CTL_TIMEOUT; i++) {
        u8 status = inb(PORT_PS2_STATUS);
        // Match the existing flush path's absent-controller check.
        if (status == 0xff)
            return -1;
        if (read ? (status & I8042_STR_OBF) : !(status & I8042_STR_IBF))
            return 0;
        // Include emulated I/O and timer overhead in the wait budget.
        if (timer_check(end))
            break;
        udelay(I8042_POLL_USEC);
    }
    return -1;
}

#endif
