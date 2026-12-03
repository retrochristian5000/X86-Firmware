// Host-side regression for the production PIIX IRQ policy.
// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../src/fw/isa-irq.h"

int main(void)
{
    assert(piix_reserved_irqs(ISA_IRQ_MASK_MISSING, 1U << 10) == (1U << 10));
    assert(piix_reserved_irqs(1U << 5, 1U << 10) == ((1U << 5) | (1U << 10)));
    assert(piix_pirq_options(ISA_IRQ_MASK_MISSING, 0) == PIIX_PIRQ_LEGACY_BITMAP);
    assert(piix_pirq_options(0, 0) == PIIX_PIRQ_MANAGED_BITMAP);
    for (unsigned int mask = 0; mask <= 0xffffU; mask++) {
        unsigned int options = piix_pirq_options(mask, 0);
        assert(options == (PIIX_PIRQ_MANAGED_BITMAP & ~mask));
        for (unsigned int preferred = 10; preferred <= 11; preferred++) {
            unsigned int alternate = preferred == 10 ? 11 : 10;
            unsigned int expected = !(mask & (1U << preferred)) ? preferred
                : !(mask & (1U << alternate)) ? alternate
                : !(mask & (1U << 5)) ? 5 : 0x80;
            unsigned int route = piix_pirq_select(preferred, mask, 1);
            assert(route == expected);
            assert((route == 0x80) == !options);
            if (route != 0x80)
                assert(options & (1U << route));
            // Old QEMU cannot reliably report IRQ5 ownership.
            unsigned int old = piix_pirq_select(preferred, mask, 0);
            assert(old == (expected == 5 ? 0x80 : expected));
        }
    }
    return 0;
}
