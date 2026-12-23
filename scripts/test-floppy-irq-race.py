#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Simulate IRQ6 delivered on the last command byte or reset release."""
from pathlib import Path
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/hw/floppy.c").read_text()
body = src[src.index("static int\nfloppy_wait_irq("):
           src.index("// Select the requested drive")]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
typedef uint8_t u8;
typedef uint32_t u32;
#define FRS_IRQ 0x80
#define FLOPPY_IRQ_TIMEOUT 5000
#define FLOPPY_PIO_TIMEOUT 1000
#define FLOPPY_DOR_IRQ 8
#define FLOPPY_DOR_RESET 4
#define DISK_RET_SUCCESS 0
#define DISK_RET_ETIMEOUT 0x80
#define DISK_RET_ECONTROLLER 0x20
#define PORT_FD_STATUS 0x3f4
#define PORT_FD_DATA 0x3f5
#define GET_BDA(x) (x)
#define SET_BDA(x, v) ((x) = (v))
#define dprintf(...) ((void)0)
#define warn_printf(...) ((void)0)
enum { IMMEDIATE, DELAYED, NEVER };
static u8 floppy_recalibration_status;
static unsigned dor, mode, pending, ticks, disables;
static unsigned remaining, response, sensed, command_irq;
static void event(void)
{
    if (mode == IMMEDIATE) {
        floppy_recalibration_status |= FRS_IRQ;
    } else if (mode == DELAYED) {
        pending = 1;
    }
}
static void floppy_dor_mask(u8 off, u8 on)
{
    unsigned old = dor;
    dor = (dor & ~off) | on;
    if (!(old & 4) && (dor & 4)) {
        event();
    }
}
static void floppy_disable_controller(void) { disables++; }
static void usleep(unsigned us) { assert(us == 4); }
static u32 timer_calc(u32 ms) { (void)ms; ticks = 0; return 4; }
static int timer_check(u32 end) { return ++ticks >= end; }
static void yield(void)
{
    if (pending) {
        floppy_recalibration_status |= FRS_IRQ;
        pending = 0;
    }
}
static u8 inb(unsigned port)
{
    if (port == PORT_FD_STATUS) {
        return response ? 0xc0 : 0x80;
    }
    assert(port == PORT_FD_DATA && response);
    response--;
    return 0;
}
static void outb(u8 value, unsigned port)
{
    assert(port == PORT_FD_DATA && !response);
    if (!remaining) {
        switch (value) {
        case 0x08:
            sensed++;
            response = 2;
            return;
        case 0x07:
            remaining = 1; command_irq = 1;
            break;
        case 0x4a:
            remaining = 1; command_irq = 2;
            break;
        case 0x0f:
            remaining = 2; command_irq = 1;
            break;
        default: assert(0);
        }
    } else if (!--remaining) {
        response = command_irq == 2 ? 7 : 0;
        event();
    }
}
"""
checks = r"""
static void setup(unsigned timing, unsigned stale, unsigned flags)
{
    mode = timing;
    floppy_recalibration_status = flags | (stale ? FRS_IRQ : 0);
    pending = ticks = disables = remaining = response = sensed = command_irq = 0;
    dor = 4;
}
int main(void)
{
    const int commands[] = {FC_RECALIBRATE, FC_SEEK, FC_READID};
    unsigned cases = 0;
    for (unsigned timing = IMMEDIATE; timing <= NEVER; timing++)
    for (unsigned stale = 0; stale < 2; stale++)
    for (unsigned flags = 0; flags < 128; flags++) {
        for (unsigned i = 0; i < sizeof(commands)/sizeof(commands[0]); i++) {
            u8 params[7] = {0};
            setup(timing, stale, flags);
            int rc = floppy_pio(commands[i], params);
            assert(rc == (timing == NEVER ? DISK_RET_ETIMEOUT : 0));
            assert(disables == (timing == NEVER));
            assert(floppy_recalibration_status == flags);
            cases++;
        }
        setup(timing, stale, flags);
        int rc = floppy_enable_controller();
        assert(rc == (timing == NEVER ? DISK_RET_ETIMEOUT : 0));
        assert(disables == (timing == NEVER));
        assert(sensed == (timing == NEVER ? 0 : 4));
        assert(floppy_recalibration_status == flags);
        cases++;
    }
    assert(cases == 3072);
}
"""
with tempfile.TemporaryDirectory(prefix="floppy-irq-race-") as tmp:
    c = Path(tmp) / "race.c"
    exe = Path(tmp) / "race"
    c.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("3072 floppy command/reset IRQ6 timing and BDA preservation cases passed")
