#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check actual ATA PIO transfer accounting with scripted controller status."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/hw/ata.c").read_text()
start = source.index("static int\nata_pio_transfer(")
end = source.index("// ATA DMA transfers", start)
body = source[start:source.rindex("/****", start, end)]
program = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef uint16_t u16;
#define GET_GLOBALFLAT(x) (x)
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define dprintf(...) ((void)0)
#define ATA_CB_STAT_BSY 0x80
#define ATA_CB_STAT_DF 0x20
#define ATA_CB_STAT_DRQ 0x08
#define ATA_CB_STAT_ERR 0x01
#ifndef CONFIG_ATA_PIO32
#define CONFIG_ATA_PIO32 0
#endif
struct drive_s { int unused; };
struct ata_channel_s { u16 iobase1, iobase2; };
struct atadrive_s { struct drive_s drive; struct ata_channel_s *chan_gf; };
struct disk_op_s { struct drive_s *drive_fl; u16 count; void *buf_fl; };
static int statuses[3];
static unsigned polls, io_calls;
static int write_direction;
static unsigned char data[1536];
static void io(u16 port, void *buf, int words, int width, int write)
{
    assert(port == 0x1f0 && words * width == 512);
    assert(buf == data + io_calls * 512);
    assert(write == write_direction);
    io_calls++;
}
#define outsl_fl(p, b, n) io(p, b, n, 4, 1)
#define outsw_fl(p, b, n) io(p, b, n, 2, 1)
#define insl_fl(p, b, n) io(p, b, n, 4, 0)
#define insw_fl(p, b, n) io(p, b, n, 2, 0)
static int pause_await_not_bsy(u16 base, u16 control)
{
    assert(base == 0x1f0 && control == 0x3f0 && polls < 3);
    assert(io_calls == polls + 1);
    return statuses[polls++];
}
""" + body + r"""
static void run(int write, unsigned n, int fail_at, int bad, int ret)
{
    struct ata_channel_s chan = {0x1f0, 0x3f0};
    struct atadrive_s drive = {.chan_gf = &chan};
    struct disk_op_s op = {&drive.drive, n, data};
    for (unsigned i = 0; i < n; i++)
        statuses[i] = i + 1 < n ? 0x48 : 0x40;
    if (fail_at >= 0)
        statuses[fail_at] = bad;
    polls = io_calls = 0;
    write_direction = write;
    assert(ata_pio_transfer(&op, write, 512) == ret);
    assert(op.count == (fail_at < 0 ? n : (unsigned)fail_at));
    assert(polls == (fail_at < 0 ? n : (unsigned)fail_at + 1));
    assert(io_calls == polls);
}
int main(void)
{
    for (int write = 0; write < 2; write++) {
        for (unsigned n = 0; n <= 3; n++) {
            run(write, n, -1, 0, 0);
            for (unsigned pos = 0; pos < n; pos++) {
                int ret = pos + 1 < n ? -6 : -7;
                run(write, n, pos, -1, -1);
                run(write, n, pos, 0x41, ret);
                run(write, n, pos, 0xc8, ret);
                run(write, n, pos, pos + 1 < n ? 0x40 : 0x48, ret);
                if (write)
                    run(write, n, pos, pos + 1 < n ? 0x68 : 0x60, ret);
            }
        }
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-pio-completion-") as tmp:
    work = Path(tmp)
    (work / "test.c").write_text(program)
    for width in (0, 1):
        subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall",
                        "-Wextra", "-Werror", f"-DCONFIG_ATA_PIO32={width}",
                        str(work / "test.c"), "-o", str(work / "test")],
                       check=True)
        subprocess.run([str(work / "test")], check=True)
print("ATA PIO confirmed-prefix cases passed at 16- and 32-bit widths")
