#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test that a stalled serial-console transmitter cannot stall POST."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/sercon.c").read_text()
putchar = source[source.index("static void sercon_putchar"):
                 source.index("static void sercon_term_reset")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define SEROFF_DATA 0
#define SEROFF_LCR 3
#define SEROFF_LSR 5
#define SER_LSR_THRE 0x20
#define SER_LCR_DLAB 0x80
#define GET_LOW(v) (v)
#define SET_LOW(v, x) ((v) = (x))
static u16 sercon_port = 0x3f8;
static u8 sercon_tx_stalled;
static u32 now_ms, thre_at_ms, writes;
static int lsr_float;
static u8 inb(u16 port)
{
    if (port == 0x3f8 + SEROFF_LSR)
        return lsr_float ? 0xff : (now_ms >= thre_at_ms ? SER_LSR_THRE : 0);
    assert(port == 0x3f8 + SEROFF_LCR);
    return 0x03;
}
static void outb(u8 val, u16 port)
{
    (void)val;
    assert(port == 0x3f8 + SEROFF_DATA);
    assert(now_ms >= thre_at_ms);
    writes++;
}
static u32 timer_calc(u32 ms) { return now_ms + ms; }
static int timer_check(u32 end) { return (int)(now_ms - end) > 0; }
static void yield(void) { now_ms++; }
"""
checks = r"""
#define STUCK 0xffffffffu
int main(void)
{
    // A transmitter that never drains costs one deadline, not one per byte.
    thre_at_ms = STUCK;
    for (int i = 0; i < 100; i++)
        sercon_putchar('x');
    assert(writes == 0);
    assert(sercon_tx_stalled);
    assert(now_ms >= 550 && now_ms < 600);

    // Output resumes as soon as the transmitter drains.
    thre_at_ms = now_ms;
    sercon_putchar('y');
    assert(writes == 1 && !sercon_tx_stalled);

    // A later stall gets a full deadline again.
    u32 start = now_ms;
    thre_at_ms = STUCK;
    sercon_putchar('z');
    assert(writes == 1 && sercon_tx_stalled && now_ms - start >= 550);

    // A slow but working transmitter is still waited for on every byte.
    sercon_tx_stalled = 0;
    for (int i = 0; i < 10; i++) {
        thre_at_ms = now_ms + 100;
        sercon_putchar('s');
    }
    assert(writes == 11 && !sercon_tx_stalled);

    // A floating bus returns at once without changing the stall state.
    lsr_float = 1;
    start = now_ms;
    sercon_putchar('f');
    assert(writes == 11 && now_ms == start && !sercon_tx_stalled);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / "sercon_stall.c"
    exe = Path(tmp) / "sercon_stall"
    src.write_text(stub + putchar + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-o", str(exe), str(src)], check=True)
    subprocess.run([str(exe)], check=True)
print("sercon stall checks passed")
