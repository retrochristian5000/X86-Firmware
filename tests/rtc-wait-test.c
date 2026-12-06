// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/rtc-wait.h"

int main(void)
{
    for (unsigned int mask = 0; mask < 65536; mask++) {
        int expected = !(mask & (1u << 2)) && !(mask & (1u << 8));
        if (rtc_wait_irq_available(mask) != expected)
            return 1;
    }
    return 0;
}
