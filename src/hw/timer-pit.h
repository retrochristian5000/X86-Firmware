// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __HW_TIMER_PIT_H
#define __HW_TIMER_PIT_H

#include "types.h"

// Scale with ceiling and saturation without a freestanding 64-bit divide.
// The two PIT conversion divisors are below 2^31.
static inline u32
timer_pit_scale(u32 value, u32 mul, u32 div)
{
    union u64_u32_u product = { .val = (u64)value * mul + div - 1 };
    u32 rem = product.hi, result = 0;

    if (rem >= div)
        return ~0U;
    for (int bit = 31; bit >= 0; bit--) {
        rem = (rem << 1) | ((product.lo >> bit) & 1);
        if (rem >= div) {
            rem -= div;
            result |= 1U << bit;
        }
    }
    return result;
}

#endif
