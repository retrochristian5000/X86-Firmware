// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __APM_IDLE_H
#define __APM_IDLE_H
#include "types.h"

// The master IRQ2 input is the cascade, not an independent wake source.
static inline int
apm_pic_can_wake(u16 mask)
{
    return (mask & 0x00fb) != 0x00fb
           || (!(mask & 0x0004) && (mask & 0xff00) != 0xff00);
}
#endif
