// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __RTC_WAIT_H
#define __RTC_WAIT_H

// Combined 8259 masks: master IRQ2 cascade and slave IRQ8.
// A set mask bit prevents delivery.
static inline int
rtc_wait_irq_available(unsigned int mask)
{
    return !(mask & 0x0104);
}

#endif
