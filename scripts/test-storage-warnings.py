#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise storage warnings with the real polling and FDC phase routines."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ata = (root / "src/hw/ata.c").read_text()
fdc = (root / "src/hw/floppy.c").read_text()
header = (root / "src/output.h").read_text()
macros = header[header.index("#define dprintf("):header.index("static inline int\ndebug_trace_level_enabled")]
program = r"""
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define ATA_CB_STAT 7
#define ATA_CB_STAT_BSY 0x80
#define PORT_FD_STATUS 0x3f4
#define PORT_FD_DATA 0x3f5
#define FLOPPY_IRQ_TIMEOUT 100
#define FLOPPY_PIO_TIMEOUT 100
#define FRS_IRQ 0x80
#define DISK_RET_SUCCESS 0
#define DISK_RET_ETIMEOUT 0x80
#define DISK_RET_ECONTROLLER 0x20
static u8 floppy_recalibration_status;
#define GET_BDA(x) (x)
#define SET_BDA(x, v) ((x) = (v))
static char logbuf[256];
static unsigned used, reads, writes, disables, delays, count;
static const u8 *samples;
static unsigned limit, timer_calls;
static void __dprintf(const char *fmt, ...) __attribute__((format(printf,1,2)));
static void __dprintf(const char *fmt, ...)
{
    va_list args;
    va_start(args, fmt);
    int n = vsnprintf(logbuf + used, sizeof(logbuf) - used, fmt, args);
    va_end(args);
    assert(n >= 0 && (unsigned)n < sizeof(logbuf) - used);
    used += n;
}
static u8 inb(u16 port)
{
    if (port == PORT_FD_DATA)
        return 0xa5;
    assert(port == PORT_FD_STATUS || port == 0x1f7);
    assert(reads < count);
    return samples[reads++];
}
static void outb(u8 val, u16 port)
{
    (void)val;
    assert(port == PORT_FD_DATA);
    writes++;
}
static u32 timer_calc(u32 ms) { assert(ms); timer_calls = 0; return 1; }
static int timer_check(u32 end) { assert(end == 1); return ++timer_calls >= limit; }
static void yield(void) { delays++; }
static void msleep(unsigned ms) { assert(ms == 1); delays++; }
static void floppy_disable_controller(void) { disables++; }
#define warn_timeout() warn_printf("Timeout\n")
""" + macros + ata[ata.index("static inline int\nawait_ide("):
                   ata.index("// Wait for the device to be not-busy.")] + ata[
    ata.index("static u32 SpinupEnd;"):
    ata.index("// Detect any drives attached to a given controller.")] + fdc[
    fdc.index("static int\nfloppy_wait_irq("):
    fdc.index("static int\nfloppy_enable_controller(")] + r"""
static void prepare(const u8 *s, unsigned n, unsigned deadline)
{
    samples = s; count = n; limit = deadline;
    used = reads = writes = disables = delays = timer_calls = 0;
    logbuf[0] = 0; floppy_recalibration_status = 0;
}
static void check(const char *message, unsigned r, unsigned w, unsigned d)
{
    if (CONFIG_DEBUG_LEVEL)
        assert(!strcmp(logbuf, message));
    else
        assert(!used);
    assert(reads == r && writes == w && disables == d);
}
int main(void)
{
    u8 p[7] = {0};
    prepare((u8[]){0x80}, 1, 1);
    assert(await_ide(0x80, 0, 0x1f0, 32000) == -1);
    check("WARNING: IDE wait timeout: base=1f0 status=80 mask=80 expected=00 timeout=32000 ms\n", 1, 0, 0);
    prepare((u8[]){0x80, 0x40}, 2, 2);
    assert(await_ide(0x80, 0, 0x1f0, 32000) == 0x40);
    check("", 2, 0, 0);
    SpinupEnd = 1;
    prepare((u8[]){0x80}, 1, 1);
    assert(powerup_await_non_bsy(0x1f0) == -1);
    check("WARNING: IDE spin-up timeout: base=1f0 status=80\n", 1, 0, 0);
    prepare((u8[]){0xff}, 1, 1);
    assert(powerup_await_non_bsy(0x1f0) == 0xff);
    check("", 1, 0, 0);
    prepare((u8[]){0x80, 0x40}, 2, 2);
    assert(powerup_await_non_bsy(0x1f0) == 0x40);
    check("", 2, 0, 0);
    prepare((u8[]){0}, 1, 1);
    assert(floppy_pio(FC_CHECKIRQ, p) == DISK_RET_ETIMEOUT);
    check("WARNING: FDC command 08: send timeout (MSR=00 bytes=0/1)\n", 1, 0, 1);
    prepare((u8[]){0xc0}, 1, 1);
    assert(floppy_pio(FC_CHECKIRQ, p) == DISK_RET_ECONTROLLER);
    check("WARNING: FDC command 08: send phase error (MSR=c0 bytes=0/1)\n", 1, 0, 1);
    prepare((u8[]){0x80, 0}, 2, 1);
    assert(floppy_pio(FC_CHECKIRQ, p) == DISK_RET_ETIMEOUT);
    check("WARNING: FDC command 08: receive timeout (MSR=00 bytes=0/2)\n", 2, 1, 1);
    prepare((u8[]){0x80, 0xc0, 0x80}, 3, 1);
    assert(floppy_pio(FC_CHECKIRQ, p) == DISK_RET_ECONTROLLER);
    check("WARNING: FDC command 08: receive phase error (MSR=80 bytes=1/2)\n", 3, 1, 1);
    prepare((u8[]){0x80, 0xc0, 0xc0, 0xc0}, 4, 1);
    assert(floppy_pio(FC_CHECKIRQ, p) == DISK_RET_ECONTROLLER);
    check("WARNING: FDC command 08: receive phase error (MSR=c0 bytes=2/2)\n", 4, 1, 1);
    prepare((u8[]){0x80, 0xc0, 0xc0, 0x80}, 4, 1);
    assert(floppy_pio(FC_CHECKIRQ, p) == DISK_RET_SUCCESS);
    assert(p[0] == 0xa5 && p[1] == 0xa5);
    check("", 4, 1, 0);
    prepare((u8[]){0x80, 0x80}, 2, 1);
    assert(floppy_pio(FC_READID, p) == DISK_RET_ETIMEOUT);
    check("WARNING: FDC command 4a: IRQ6 timeout\n", 2, 2, 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-storage-warnings-") as tmp:
    c = Path(tmp) / "test.c"
    c.write_text(program)
    exe = Path(tmp) / "test"
    for level in (0, 1):
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        f"-DCONFIG_DEBUG_LEVEL={level}", str(c), "-o", str(exe)],
                       check=True)
        subprocess.run([str(exe)], check=True)
print("Storage warnings: 24 diagnostic, quiet-mode and I/O behavior cases passed")
