#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise bus-master completion and handoff with scripted controller I/O."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/hw/ata.c").read_text()
start = source.index("static int\nata_dma_transfer(")
end = source.index("// Transfer data to harddrive using PIO protocol.", start)
body = source[start:source.rindex("/****", start, end)]
header = (root / "src/hw/ata-bmdma-status.h").read_text()
program = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_ATA_DMA 1
#define GET_GLOBALFLAT(x) (x)
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define dprintf(...) ((void)0)
#define error_printf(...) ((void)0)
#define ATA_CB_STAT_BSY 0x80
#define ATA_CB_STAT_DF 0x20
#define ATA_CB_STAT_DRQ 0x08
#define ATA_CB_STAT_ERR 0x01
#define ATA_CB_STAT 7
#define ATA_CB_ERR 1
#define ATA_CB_ASTAT 6
#define IDE_TIMEOUT 32000
#define BM_CMD 0
#define BM_CMD_START 1
#define BM_STATUS 2
#define BM_STATUS_ACTIVE 1
#define BM_STATUS_ERROR 2
#define BM_STATUS_IRQ 4
struct drive_s { int unused; };
struct ata_channel_s { u16 iobase1, iobase2, iomaster; };
struct atadrive_s { struct drive_s drive; struct ata_channel_s *chan_gf; };
struct disk_op_s { struct drive_s *drive_fl; void *buf_fl; };

static u8 command, status, completion, caps;
static int ide_status, timeout, started, stopped, ata_read, acked, yields, warnings;
static u8 inb(u16 port)
{
    if (port == 0xc000)
        return command;
    if (port == 0xc002)
        return status;
    assert(port == 0x1f7 && stopped);
    ata_read++;
    return ide_status;
}
static void outb(u8 val, u16 port)
{
    if (port == 0xc000) {
        command = val;
        if (val & 1) {
            assert(!started);
            started++;
        } else {
            assert(started && !stopped);
            stopped++;
            status &= ~1;
        }
    } else {
        assert(port == 0xc002 && stopped && ata_read && !acked);
        assert(val == (caps | 6));
        status = (status & ~(val & 6)) & ~0x60;
        status |= val & 0x60;
        acked++;
    }
}
static int pause_await_not_bsy(u16 base, u16 control)
{
    assert(base == 0x1f0 && control == 0x3f0 && stopped);
    ata_read++;
    return ide_status;
}
static u32 timer_calc(u32 ms) { assert(ms == IDE_TIMEOUT); return 1; }
static int timer_check(u32 end) { assert(end == 1); return timeout; }
static void warn_printf(const char *fmt, ...)
{
    assert(!strcmp(fmt, "IDE DMA timeout: bus-master=%x status=%02x\n"));
    va_list args;
    va_start(args, fmt);
    assert(va_arg(args, int) == 0xc000);
    assert(va_arg(args, int) == status);
    va_end(args);
    warnings++;
}
static void yield(void) { yields++; status = caps | completion; }
""" + header + body + r"""
static void run(u8 cap, u8 initial, u8 final, int ide, int timed_out,
                int expected)
{
    struct ata_channel_s chan = {0x1f0, 0x3f0, 0xc000};
    struct atadrive_s drive = {.chan_gf = &chan};
    struct disk_op_s op = {.drive_fl = &drive.drive};
    command = 8;
    caps = cap;
    status = caps | initial;
    completion = final;
    ide_status = ide;
    timeout = timed_out;
    started = stopped = ata_read = acked = yields = warnings = 0;
    assert(ata_dma_transfer(&op) == expected);
    assert(started == 1 && stopped == 1 && ata_read == 1 && acked == 1);
    assert(command == 8 && status == caps);
    assert(yields == (initial == 1 && !timeout));
    assert(warnings == (initial == 1 && timeout));
}
int main(void)
{
    for (unsigned cap = 0; cap <= 0x60; cap += 0x20) {
        run(cap, 4, 0, 0x40, 0, 0);
        run(cap, 1, 4, 0x40, 0, 0);
        run(cap, 6, 0, 0x41, 0, -1);
        run(cap, 2, 0, 0x40, 0, -1);
        run(cap, 0, 0, 0x40, 0, -1);
        run(cap, 4, 0, 0x48, 0, -1);
        run(cap, 4, 0, 0x60, 0, -1);
        run(cap, 4, 0, -1, 0, -1);
        run(cap, 1, 0, 0x80, 1, -1);
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-dma-handoff-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(program)
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall",
                    "-Wextra", "-Werror", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("ATA DMA handoff: 36 success/error/timeout and capability cases passed")
