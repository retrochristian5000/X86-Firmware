// SPDX-License-Identifier: LGPL-3.0-or-later
// Verify the SeaBIOS TSC projection against normal 64-bit arithmetic.
#include "hw/timer-shift.h"
#include "hw/timer-pit.h"

int
main(void)
{
    static const struct {
        u32 low;
        u32 high;
    } inputs[] = {
        { 0, 0 },
        { 0xffffffff, 0xffffffff },
        { 0x89abcdef, 0x01234567 },
        { 0, 0x80000000 },
        { 0x80000000, 0 },
        { 1, 1 },
    };

    for (u32 i = 0; i < sizeof(inputs) / sizeof(inputs[0]); i++) {
        u64 value = ((u64)inputs[i].high << 32) | inputs[i].low;

        for (u32 shift = 0; shift < 64; shift++) {
            u32 expected = (u32)(value >> shift);

            if (timer_tsc_low32(inputs[i].low, inputs[i].high, shift)
                != expected)
                return 1;
        }
        if (timer_tsc_low32(inputs[i].low, inputs[i].high, 64) != 0
            || timer_tsc_low32(inputs[i].low, inputs[i].high, 255) != 0)
            return 2;
    }
    static const u32 pit_inputs[] = {
        0, 1, 21, 22, 1000, 0x1800b0, 78187493, 0xffffffff,
    };
    for (u32 i = 0; i < sizeof(pit_inputs) / sizeof(pit_inputs[0]); i++) {
        u32 input = pit_inputs[i];
        u64 ms = ((u64)input * 196608000U + 3579544U) / 3579545U;
        u64 ticks = ((u64)input * 3579545U + 196607999U) / 196608000U;
        if (timer_pit_scale(input, 196608000U, 3579545U)
            != (ms > 0xffffffffULL ? 0xffffffffU : (u32)ms))
            return 3;
        if (timer_pit_scale(input, 3579545U, 196608000U) != ticks)
            return 4;
    }
    return 0;
}
