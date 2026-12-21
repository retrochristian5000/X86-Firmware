#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Mock the real INT 13h/16h dispatcher and floppy change operation."""
from pathlib import Path
import subprocess
import tempfile
import shutil

root = Path(__file__).resolve().parents[1]
disk = (root / "src/disk.c").read_text()
floppy = (root / "src/hw/floppy.c").read_text()
block = (root / "src/block.h").read_text()
status = (root / "src/std/disk.h").read_text()
defines = "\n".join(line for line in (block + "\n" + status).splitlines()
                    if line.startswith(("#define CMD_MEDIACHANGE",
                                        "#define DISK_RET_", "#define DTYPE_FLOPPY")))
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
#define EXTSTART_HD 0x80
#define FLOPPY_DIR_DSKCHG 0x80
#define PORT_FD_DIR 0x3f7
#define FLOPPY_MOTOR_TICKS 37
#define GET_FLATPTR(x) (x)
#define GET_GLOBALFLAT(x) (x)
#define GET_BDA(x) (bda.x)
#define SET_BDA(x, v) (bda.x = (v))
struct drive_s { u8 type, floppy_type, cntl_id; };
struct disk_op_s { struct drive_s *drive_fl; int command; int count; };
struct bregs { u8 ah, dl; int cf; };
static struct {
    u8 floppy_media_state[2], floppy_recalibration_status;
    u8 floppy_motor_counter, floppy_last_status, disk_last_status;
} bda;
static int selected, changed, empty, select_error, steps, selections;
static int floppy_has_changeline(u8 t) { return t >= 2 && t <= 5; }
static int floppy_drive_select(u8 id)
{
    selected = id;
    selections++;
    return select_error;
}
static u8 inb(int port)
{
    assert(port == PORT_FD_DIR && selected == 1);
    return changed ? FLOPPY_DIR_DSKCHG : 0;
}
static int floppy_drive_recal(u8 id)
{
    bda.floppy_recalibration_status |= 1 << id;
    return 0;
}
static int floppy_check_media(struct drive_s *d, u8 id)
{
    assert(d->cntl_id == id);
    steps++;
    if (empty)
        return DISK_RET_ETIMEOUT;
    changed = 0;
    return 0;
}
static void disk_ret(struct bregs *r, int status)
{
    r->ah = status;
    r->cf = !!status;
    if (r->dl < EXTSTART_HD)
        bda.floppy_last_status = status;
    else
        bda.disk_last_status = status;
}
"""
dispatch = r"""
static int send_disk_op(struct disk_op_s *op)
{
    assert(op->command == CMD_MEDIACHANGE && op->count == 0);
    return floppy_media_change(op);
}
"""
checks = r"""
static void check(struct bregs *r, struct drive_s *d, int expected)
{
    disk_1316(r, d);
    assert(r->ah == expected && r->cf == !!expected);
    assert((r->dl < EXTSTART_HD ? bda.floppy_last_status
                               : bda.disk_last_status) == expected);
}
int main(void)
{
    struct drive_s d = {DTYPE_FLOPPY, 4, 1};
    struct bregs r = {.dl = 1};
    bda.floppy_media_state[0] = bda.floppy_media_state[1] = 0x17;
    bda.floppy_recalibration_status = 3;
    check(&r, &d, 0);
    assert(!steps && bda.floppy_media_state[1] == 0x17);
    changed = 1;
    check(&r, &d, 6);
    assert(steps == 1 && !bda.floppy_media_state[1]);
    assert(bda.floppy_media_state[0] == 0x17 && bda.floppy_recalibration_status == 1);
    check(&r, &d, 0);
    assert(steps == 1);
    changed = empty = 1;
    check(&r, &d, 0x80);
    check(&r, &d, 0x80);
    empty = 0;
    check(&r, &d, 6);
    check(&r, &d, 0);
    select_error = 0x20;
    check(&r, &d, 0x20);
    int prev = selections;
    d.floppy_type = 1;
    check(&r, &d, 6);
    assert(selections == prev);
    d.type = 0;
    check(&r, &d, 6);
    r.dl = 0x80;
    check(&r, &d, 1);
    assert(selections == prev);
    return 0;
}
"""
body = floppy[floppy.index("static int\nfloppy_media_change("):
              floppy.index("// Prepare a floppy for a data transfer.")]
handler = disk[disk.index("static void\ndisk_1316("):
               disk.index("// IBM/MS installation check")]
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-int13-change-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(defines + "\n" + stub + body + dispatch + handler + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("INT 13h media change: 11 status checks passed")
