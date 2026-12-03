// SPDX-License-Identifier: LGPL-3.0-or-later
// Host test: cc -std=c99 -Wall -Wextra -Werror scripts/test-i8042-poll.c -o /tmp/test-i8042-poll
#include <assert.h>
#include <stdint.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define PORT_PS2_STATUS 0x64
#define I8042_STR_OBF 1
#define I8042_STR_IBF 2

static u32 now, io_cost, delay_cost;
static unsigned polls, ready_at;
static u8 waiting, ready;

static u32 timer_calc(u32 ms) { return now + ms * 1000; }
static int timer_check(u32 end) { return (int32_t)(now - end) > 0; }
static void udelay(u32 us) { now += us + delay_cost; }
static u8 inb(unsigned port)
{
    assert(port == PORT_PS2_STATUS);
    now += io_cost;
    return ++polls >= ready_at ? ready : waiting;
}

#include "../src/hw/ps2-poll.h"

static void setup(u8 w, u8 r, unsigned at, u32 overhead)
{
    now = 0;
    polls = 0;
    ready_at = at;
    waiting = w;
    ready = r;
    io_cost = overhead;
    delay_cost = 0;
}

int main(void)
{
    setup(0, 1, 3, 0);
    assert(i8042_poll_ready(1) == 0 && polls == 3 && now == 100);
    setup(2, 0, 3, 0);
    assert(i8042_poll_ready(0) == 0 && polls == 3);
    setup(0xff, 0xff, 1, 0);
    assert(i8042_poll_ready(1) == -1 && polls == 1 && now == 0);
    setup(0xff, 0xff, 1, 0);
    assert(i8042_poll_ready(0) == -1 && polls == 1 && now == 0);
    setup(0, 0, 20000, 200);
    assert(i8042_poll_ready(1) == -1 && polls < 2100);
    assert(now > 500000 && now <= 500250);
    setup(2, 2, 20000, 200);
    now = UINT32_MAX - 100000;
    u32 start = now;
    assert(i8042_poll_ready(0) == -1 && polls < 2100);
    assert(now - start > 500000 && now - start <= 500250);
    setup(0, 0, 20000, 0);
    assert(i8042_poll_ready(1) == -1 && polls == I8042_CTL_TIMEOUT);
    return 0;
}
