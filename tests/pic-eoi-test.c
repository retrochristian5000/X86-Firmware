// Host-side regression for the specific PIC EOI helper.
// Run: cc -std=c99 -Wall -Wextra -Werror -Isrc tests/pic-eoi-test.c -o /tmp/pic-eoi-test
// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include <stdint.h>

// Replace x86 I/O with a recorder; test the actual firmware helper.
#define __X86_H
#define CONFIG_HARDWARE_IRQ 1
typedef uint8_t u8;
typedef uint16_t u16;
struct segoff_s;

static struct {
    uint16_t port;
    uint8_t value;
} writes[2];
static unsigned int count;

static void outb(uint8_t value, uint16_t port)
{
    assert(count < 2);
    writes[count].port = port;
    writes[count++].value = value;
}

#include "../src/hw/pic.h"

int main(void)
{
    for (unsigned int irq = 0; irq < 16; irq++) {
        count = 0;
        pic_eoi_irq(irq);
        if (irq < 8) {
            assert(count == 1);
            assert(writes[0].port == PORT_PIC1_CMD);
            assert(writes[0].value == (0x60 | irq));
        } else {
            assert(count == 2);
            assert(writes[0].port == PORT_PIC2_CMD);
            assert(writes[0].value == (0x60 | (irq - 8)));
            assert(writes[1].port == PORT_PIC1_CMD);
            assert(writes[1].value == 0x62);
        }
    }

    count = 0;
    pic_eoi_irq(16);
    assert(count == 0);
    return 0;
}
