#!/usr/bin/env python3
"""Exercise INT 1Ah alarm setup with a deterministic IRQ during UIP wait."""
# SPDX-License-Identifier: LGPL-3.0-or-later

import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path,
                    default=Path(__file__).resolve().parents[1] / "src/clock.c")
source = parser.parse_args().source.read_text()
start = source.index("static void\nhandle_1a06(")
end = source.index("\n}", start) + 2

preamble = r"""
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>

typedef uint8_t u8;
struct bregs { uint16_t ax; u8 ch, cl, dh; bool failed; };
#define CMOS_STATUS_B 0x0b
#define CMOS_RTC_SECONDS_ALARM 1
#define CMOS_RTC_MINUTES_ALARM 3
#define CMOS_RTC_HOURS_ALARM 5
#define RTC_B_SET 0x80
#define RTC_B_PIE 0x40
#define RTC_B_AIE 0x20
static u8 status_b, after_irq, alarm[3];
static unsigned writes, waits;
static bool timeout;

static u8 rtc_read(unsigned reg)
{
    assert(reg == CMOS_STATUS_B);
    return status_b;
}
static void rtc_write(unsigned reg, u8 value)
{
    writes++;
    switch (reg) {
    case CMOS_STATUS_B:
        status_b = value;
        break;
    case CMOS_RTC_SECONDS_ALARM:
        alarm[0] = value;
        break;
    case CMOS_RTC_MINUTES_ALARM:
        alarm[1] = value;
        break;
    case CMOS_RTC_HOURS_ALARM:
        alarm[2] = value;
        break;
    default:
        assert(0);
    }
}
static int rtc_updating(void)
{
    /* A completed interval wait may release PIE, or a DOS IRQ handler
     * may enable an interval or install an alarm before we return. */
    waits++;
    status_b = after_irq;
    return timeout ? -1 : 0;
}
static void set_invalid(struct bregs *r) { r->failed = true; }
static void set_success(struct bregs *r) { r->failed = false; }
"""

tests = r"""
int main(void)
{
    unsigned checks = 0;
    for (unsigned initial = 0; initial < 256; initial++) {
        for (unsigned after = 0; after < 256; after++) {
            for (unsigned t = 0; t <= 1; t++) {
                struct bregs r = { .ch = 0x12, .cl = 0x34, .dh = 0x56 };
                status_b = initial;
                after_irq = after;
                timeout = t;
                writes = waits = 0;
                alarm[0] = 0x01;
                alarm[1] = 0x02;
                alarm[2] = 0x03;
                handle_1a06(&r);
                bool rejected = (initial & RTC_B_AIE) || t ||
                                (after & RTC_B_AIE);
                u8 expected = initial & RTC_B_AIE ? initial :
                              rejected ? after : (after & ~RTC_B_SET) | RTC_B_AIE;
                if (r.failed != rejected || status_b != expected ||
                    writes != (rejected ? 0 : 4)) {
                    fprintf(stderr, "initial=%#x after IRQ=%#x timeout=%u: "
                            "status=%#x expected=%#x, failed=%d writes=%u\n",
                            initial, after, t, status_b, expected, r.failed,
                            writes);
                    assert(0);
                }
                assert(waits == !(initial & RTC_B_AIE));
                assert(alarm[0] == (rejected ? 1 : 0x56));
                assert(alarm[1] == (rejected ? 2 : 0x34));
                assert(alarm[2] == (rejected ? 3 : 0x12));
                checks++;
            }
        }
    }
    printf("%u RTC alarm race and ownership cases passed\n", checks);
}
"""

with tempfile.TemporaryDirectory() as temp:
    c = Path(temp) / "test.c"
    exe = Path(temp) / "test"
    c.write_text(preamble + "\n" + source[start:end] + "\n" + tests)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
