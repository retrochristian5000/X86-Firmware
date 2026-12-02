// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __SMM_ACK_H
#define __SMM_ACK_H

#define SMM_ACK_OK 0
#define SMM_ACK_PENDING 1
#define SMM_ACK_BAD_REV 2
#define SMM_ACK_POLL_LIMIT 1000000U

// Do not depend on a calibrated clock: SMM precedes timer_setup().
static inline unsigned char
smm_wait_ack(unsigned char (*read_status)(void), unsigned int limit)
{
    while (limit--) {
        unsigned char status = read_status();
        if (status != SMM_ACK_PENDING)
            return status;
    }
    return SMM_ACK_PENDING;
}

#endif
