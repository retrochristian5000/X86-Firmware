#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual floppy preparation function with mocked hardware."""
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/hw/floppy.c").read_text()
prep = src[src.index("static int\nfloppy_prep("):
           src.index("/****************************************************************\n * Floppy DMA transfer")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
#define GET_GLOBALFLAT(x) (x)
#define GET_BDA(x) (bda.x)
#define SET_BDA(x, v) (bda.x = (v))
#define FMS_MEDIA_DRIVE_ESTABLISHED 0x10
#define FLOPPY_MOTOR_TICKS 37
#define FLOPPY_DIR_DSKCHG 0x80
#define PORT_FD_DIR 0x3f7
#define DISK_RET_SUCCESS 0
struct drive_s { u8 cntl_id, floppy_type; };
static struct {
    u8 floppy_recalibration_status, floppy_media_state[2];
    u8 floppy_track[2], floppy_motor_counter;
} bda;
static int selected = -1, changed, empty, recal, sense, specify, seeks;
static int floppy_has_changeline(u8 t) { return t >= 2 && t <= 5; }
static int floppy_drive_select(u8 id) { selected = id; return 0; }
static u8 inb(int port)
{
    assert(port == PORT_FD_DIR && selected == 1);
    return changed ? FLOPPY_DIR_DSKCHG : 0;
}
static int floppy_drive_recal(u8 id)
{
    recal++;
    bda.floppy_recalibration_status |= 1 << id;
    bda.floppy_track[id] = 0;
    return 0;
}
static int floppy_check_media(struct drive_s *d, u8 id)
{
    assert(d->cntl_id == id);
    if (empty)
        return 0x80;
    changed = 0;
    return 0;
}
static int floppy_media_sense(struct drive_s *d)
{
    sense++;
    bda.floppy_media_state[d->cntl_id] = FMS_MEDIA_DRIVE_ESTABLISHED;
    return 0;
}
static int floppy_drive_specify(void) { specify++; return 0; }
static int floppy_drive_seek(u8 id, u8 cylinder)
{
    seeks++;
    bda.floppy_track[id] = cylinder;
    return 0;
}
"""
checks = r"""
int main(void)
{
    struct drive_s drive = {1, 4};
    bda.floppy_recalibration_status = 3;
    bda.floppy_media_state[0] = 0x17;
    bda.floppy_media_state[1] = 0x17;
    bda.floppy_track[1] = 2;
    assert(!floppy_prep(&drive, 2));
    assert(selected == 1 && !recal && !sense && !specify && !seeks);
    changed = empty = 1;
    assert(floppy_prep(&drive, 2) == 0x80);
    assert(recal == 1 && !sense && !specify);
    assert(!bda.floppy_media_state[1]);
    assert(bda.floppy_media_state[0] == 0x17);
    assert(bda.floppy_recalibration_status & 1);
    empty = 0;
    assert(!floppy_prep(&drive, 2));
    assert(recal == 2 && sense == 1 && specify == 1 && seeks == 1);
    assert(!floppy_prep(&drive, 2));
    assert(recal == 2 && sense == 1 && specify == 1 && seeks == 1);
    changed = 1;
    assert(!floppy_prep(&drive, 3));
    assert(recal == 3 && sense == 2 && specify == 2 && seeks == 2);
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-floppy-change-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + prep + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("SeaBIOS floppy media change: cached, eject, insert and repeat swap checks passed")
