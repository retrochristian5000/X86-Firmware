// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/apm-idle.h"

#define CHECK(x) do { if (!(x)) __builtin_trap(); } while (0)

int main(void)
{
    CHECK(!apm_pic_can_wake(0xffff));
    CHECK(!apm_pic_can_wake(0xfffb));
    CHECK(!apm_pic_can_wake(0xfeff));
    CHECK(apm_pic_can_wake(0xfffe));
    CHECK(apm_pic_can_wake(0xfefb));
    for (u32 mask = 0; mask <= 0xffff; mask++) {
        int expected = 0;
        for (unsigned irq = 0; irq < 16; irq++) {
            if (irq == 2 || (irq >= 8 && (mask & 4)))
                continue;
            if (!(mask & (1U << irq)))
                expected = 1;
        }
        CHECK(apm_pic_can_wake(mask) == expected);
    }
    return 0;
}
