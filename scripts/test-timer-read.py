#!/usr/bin/env python3
"""Exercise the firmware's PIT/PM timer sample across injected IRQs."""
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(sys.argv[1] if len(sys.argv) > 1 else
              Path(__file__).resolve().parents[1] / "src/hw/timer.c").read_text()
start = source.index("static u32\ntimer_adjust_bits(")
end = source.index("// Return the TSC value", start)
functions = source[start:end]
harness = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
union u64_u32_u { struct { u32 lo, hi; }; u64 val; };
#define CONFIG_TSC_TIMER 1
#define CONFIG_PMTIMER 1
#define PORT_PIT_COUNTER0 0x40
#define PORT_PIT_MODE 0x43
#define PM_SEL_TIMER0 0
#define PM_ACCESS_LATCH 0
#define IF 0x200

static u32 TimerLast, now, flags, nested;
static u16 TimerPort, latched;
static u8 ShiftTSC;
static unsigned remaining, inject_at, pending, serviced, flag_ops;
static u32 timer_read(void);

static void deliver(void)
{
    if (pending && (flags & IF)) {
        u32 saved = flags;
        pending = 0;
        flags &= ~IF;
        serviced++;
        nested = timer_read();
        flags = saved;
    }
}

static void inject(unsigned boundary)
{
    if (inject_at == boundary) {
        inject_at = 0;
        pending = 1;
        now++;
        deliver();
    }
}

static u32 save_flags(void) { flag_ops++; return flags; }
static void irq_disable(void) { flags &= ~IF; }
static void restore_flags(u32 saved) { flags = saved; deliver(); }
static void outb(u8 val, u16 port)
{
    assert(port == PORT_PIT_MODE && val == 0);
    if (!remaining) {
        latched = (u16)-now;
        remaining = 2;
    }
    inject(1);
}

static u8 inb(u16 port)
{
    assert(port == PORT_PIT_COUNTER0);
    /* A read without a latch uses the live counting element. */
    u16 value = remaining ? latched : (u16)-now;
    u8 result = remaining == 1 ? value >> 8 : value;
    if (remaining)
        remaining--;
    inject(remaining ? 2 : 3);
    return result;
}

static u32 inl(u16 port)
{
    assert(port == 0x408);
    u32 value = now;
    inject(3);
    return value;
}

static u32 get_last(void) { u32 value = TimerLast; inject(4); return value; }
#define GET_LOW(x) get_last()
#define SET_LOW(x, v) ((x) = (v))
#define GET_GLOBAL(x) (x)
static u64 rdtscll(void) { return 0x12345678; }
static u32 timer_tsc_low32(u32 lo, u32 hi, u8 shift)
{
    assert(hi == 0 && shift == 0);
    return lo;
}
"""
tests = r"""
static void run(unsigned port, unsigned at, u32 first, u32 initial_flags)
{
    TimerPort = port;
    now = first;
    flags = initial_flags;
    TimerLast = first - 1;
    nested = 0;
    remaining = pending = serviced = flag_ops = 0;
    inject_at = at;
    u32 value = timer_read();
    assert(value == first);
    assert(flags == initial_flags);
    assert(remaining == 0);
    if (initial_flags & IF) {
        assert(serviced == 1 && nested == first + 1);
    } else {
        assert(serviced == 0 && pending == 1);
        assert(TimerLast == first);
        flags |= IF;
        deliver();
        assert(nested == first + 1);
    }
    assert(TimerLast == first + 1);
}

int main(void)
{
    unsigned cases = 0;
    for (unsigned at = 1; at <= 4; at++) {
        for (unsigned enabled = 0; enabled <= 1; enabled++) {
            run(0x40, at, 0x1234, enabled ? IF : 0);
            run(0x40, at, 0xffff, enabled ? IF : 0);
            cases += 2;
        }
    }
    for (unsigned at = 3; at <= 4; at++) {
        for (unsigned enabled = 0; enabled <= 1; enabled++) {
            run(0x408, at, 0xffffff, enabled ? IF : 0);
            cases++;
        }
    }
    TimerPort = 0;
    flags = IF;
    flag_ops = 0;
    assert(timer_read() == 0x12345678 && flags == IF && flag_ops == 0);
    printf("%u PIT/PM regression cases plus unchanged TSC path passed\n", cases);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(harness + functions + tests)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-function", "-O2", str(c), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
