#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual disk dispatcher completion checks in both execution modes."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/block.c").read_text()
body = src[src.index("int\nprocess_op(struct disk_op_s *op)"):]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define GET_FLATPTR(x) (x)
#define MODESEGMENT mode
#define dprintf(...) ((void)0)
#define CMD_READ 2
#define CMD_WRITE 3
#define CMD_VERIFY 4
#define CMD_SEEK 7
#define DISK_RET_EBOUNDARY 9
#define DISK_RET_ECONTROLLER 0x20
struct drive_s { u16 blksize; };
struct disk_op_s {
    struct drive_s *drive_fl;
    u64 lba;
    void *buf_fl;
    u16 count;
    u8 command;
};
static int mode, status, calls;
static u16 returned;
static int process_op_16(struct disk_op_s *op)
{
    assert(mode);
    calls++;
    op->count = returned;
    return status;
}
static int process_op_32(struct disk_op_s *op)
{
    assert(!mode);
    calls++;
    op->count = returned;
    return status;
}
"""
checks = r"""
static void check(u8 cmd, u16 size, u16 requested, u16 actual,
                  int error, int expected, u16 count, int dispatched)
{
    struct drive_s drive = {size};
    struct disk_op_s op = { .drive_fl = &drive, .count = requested,
                           .command = cmd };
    returned = actual;
    status = error;
    calls = 0;
    assert(process_op(&op) == expected);
    assert(op.count == count && calls == dispatched);
}
int main(void)
{
    for (mode = 0; mode < 2; mode++) {
        for (u8 cmd = CMD_READ; cmd <= CMD_WRITE; cmd++) {
            check(cmd, 512, 2, 2, 0, 0, 2, 1);
            check(cmd, 512, 2, 1, 0, 0x20, 1, 1);
            check(cmd, 512, 2, 0, 0, 0x20, 0, 1);
            check(cmd, 512, 2, 3, 0, 0x20, 0, 1);
            check(cmd, 512, 2, 3, 4, 0x20, 0, 1);
            check(cmd, 512, 2, 1, 4, 4, 1, 1);
            check(cmd, 512, 2, 2, 4, 4, 0, 1);
            check(cmd, 512, 128, 128, 0, 0, 128, 1);
            check(cmd, 512, 129, 129, 0, 9, 0, 0);
            check(cmd, 2048, 32, 32, 0, 0, 32, 1);
            check(cmd, 2048, 33, 33, 0, 9, 0, 0);
            check(cmd, 512, 0, 0, 0, 0, 0, 1);
        }
        /* Other commands do not necessarily transfer data. */
        check(CMD_VERIFY, 512, 2, 0, 0, 0, 0, 1);
        check(CMD_SEEK, 512, 1, 0, 0, 0, 0, 1);
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-sector-completion-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("52 BIOS sector completion cases passed")
