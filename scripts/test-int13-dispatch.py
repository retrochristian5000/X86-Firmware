#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise INT 13h drive dispatch and EDD installation handshake."""
from pathlib import Path
import shutil
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/disk.c").read_text()
edd = src[src.index("static void\ndisk_1341("):
          src.index("// IBM/MS extended read")]
dispatch = src[src.index("static void\ndisk_missing("):
               src.index("void VISIBLE16\nhandle_40(")]
floppy_count = src[src.index("static u8\nfloppy_drive_count("):
                   src.index("// read disk drive parameters")]
entry = src[src.index("void VISIBLE16\nhandle_13("):
            src.index("// record completion in BIOS task complete flag")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define CONFIG_DRIVES 1
#define CONFIG_CDROM_EMU 1
#define GET_LOW(x) (x)
#define GET_GLOBAL(x) (x)
#define VISIBLE16
#define DEBUG_HDL_13 0
#define debug_enter(...) ((void)0)
#define EXTSTART_HD 0x80
#define EXTSTART_CD 0xe0
#define EXTTYPE_FLOPPY 0
#define EXTTYPE_HD 1
#define EXTTYPE_CD 2
#define DISK_RET_SUCCESS 0
#define DISK_RET_EPARAM 1
struct bregs {
    union { u16 ax; struct { u8 al, ah; }; };
    union { u16 dx; struct { u8 dl, dh; }; };
    u16 bx, cx, es, di;
    int cf;
};
struct drive_s { int id; };
static struct drive_s drives[3][2] = {
    {{0}, {1}}, {{2}, {3}}, {{4}, {5}}
};
static int last_id, calls;
static u8 status_drive;
static u8 FloppyCount = 2;
static u8 present[3] = {2, 2, 2};
static struct { u8 media, emulated_drive; } CDEmu;
static struct drive_s emulated = {6};
static struct drive_s *cdemu_drive_gf = &emulated;
static int initiated;
static void __attribute__((unused)) cdemu_134a(struct bregs *r)
{ initiated++; r->cf = 0; }
static void cdemu_134b(struct bregs *r) { assert(0); }
static void cdemu_134c(struct bregs *r) { assert(0); }
static void cdemu_134d(struct bregs *r) { assert(0); }

static void disk_ret(struct bregs *r, int status)
{
    status_drive = r->dl;
    r->ah = status;
    r->cf = !!status;
}
static struct drive_s *getDrive(u8 type, u8 index)
{
    assert(type < 3);
    return index < present[type] ? &drives[type][index] : 0;
}
"""
helpers = r"""
static void disk_13(struct bregs *r, struct drive_s *d)
{
    calls++;
    last_id = d->id;
    if (r->ah == 0x41)
        disk_1341(r, d);
    else
        disk_ret(r, DISK_RET_SUCCESS);
}
static void disk_13XX(struct bregs *r, struct drive_s *d)
{ disk_ret(r, DISK_RET_EPARAM); }
static void floppy_13(struct bregs *r, struct drive_s *d)
{
    calls++;
    last_id = d->id;
    disk_ret(r, r->ah == 0x41 ? DISK_RET_EPARAM : DISK_RET_SUCCESS);
}
"""
checks = r"""
static void check(u8 dl, u8 ah, u16 bx, int id, int success)
{
    struct bregs r = {.ah = ah, .dl = dl, .bx = bx, .cx = 0xabcd, .cf = 1};
    last_id = -1;
    calls = 0;
    handle_13(&r);
    assert(calls == (id >= 0) && last_id == id);
    assert(r.dl == dl && r.cf == !success);
    if (ah == 0x41 && success)
        assert(r.ah == 0x30 && r.bx == 0xaa55 && r.cx == 7);
    else if (!success)
        assert(r.ah == DISK_RET_EPARAM && r.bx == bx && r.cx == 0xabcd);
}
static void absent(u8 dl, u8 ah, int count)
{
    struct bregs r = {.ah = ah, .al = 0x55, .dl = dl, .dh = 0x99,
                      .bx = 0x1234, .cx = 0xabcd, .es = 0xcafe,
                      .di = 0xbeef, .cf = 1};
    calls = 0;
    handle_13(&r);
    assert(!calls && !r.cf && !r.ah);
    if (ah == 0x08)
        assert(!r.ax && !r.bx && !r.cx && !r.dh && !r.es && !r.di
               && r.dl == count);
    else if (dl >= EXTSTART_HD)
        assert(!r.cx && !r.dx && status_drive == dl);
}
int main(void)
{
    struct bregs emu = {.ah = 0x4a, .dl = 0xe0, .cf = 1};
    handle_13(&emu);
    assert(initiated == 1 && !emu.cf);
    /* Each call selects its own drive, with no cached prior DL. */
    check(0x80, 0x02, 0, 2, 1);
    check(0x81, 0x02, 0, 3, 1);
    check(0x80, 0x02, 0, 2, 1);
    check(0x00, 0x02, 0, 0, 1);
    check(0x01, 0x02, 0, 1, 1);
    check(0xe0, 0x02, 0, 4, 1);
    check(0xe1, 0x02, 0, 5, 1);
    check(0x02, 0x02, 0, -1, 0);
    check(0x82, 0x02, 0, -1, 0);
    check(0xff, 0x02, 0, -1, 0);
    const u8 fixed[] = {0x80, 0x81, 0xe0};
    const u16 wrong[] = {0, 0xaa55, 0xffff, 0x55ab};
    for (unsigned i = 0; i < sizeof(fixed); i++) {
        int id = i + 2;
        check(fixed[i], 0x41, 0x55aa, id, 1);
        for (unsigned j = 0; j < sizeof(wrong)/sizeof(*wrong); j++)
            check(fixed[i], 0x41, wrong[j], id, 0);
    }
    check(0x82, 0x41, 0x55aa, -1, 0);
    check(0x00, 0x41, 0x55aa, 0, 0);
    /* Q167685: emulated A:, old A: becomes B:, old B: hidden. */
    for (u8 media = 1; media <= 3; media++) {
        CDEmu.media = media;
        CDEmu.emulated_drive = 0;
        check(0, 0x02, 0, 6, 1);
        check(1, 0x02, 0, 0, 1);
        check(2, 0x02, 0, -1, 0);
        check(0x80, 0x02, 0, 2, 1);
        check(0xe0, 0x02, 0, 4, 1);
    }
    /* Hard-disk emulation shifts disks, not floppies or optical drives. */
    CDEmu.media = 4;
    CDEmu.emulated_drive = 0x80;
    check(0, 0x02, 0, 0, 1);
    check(1, 0x02, 0, 1, 1);
    check(0x80, 0x02, 0, 6, 1);
    check(0x81, 0x02, 0, 2, 1);
    check(0x82, 0x02, 0, 3, 1);
    check(0xe0, 0x02, 0, 4, 1);
    CDEmu.media = 0;
    check(1, 0x02, 0, 1, 1);
    check(0x80, 0x02, 0, 2, 1);
    for (u8 n = 0; n <= 2; n++) {
        present[0] = FloppyCount = n;
        present[1] = n;
        for (u8 d = n; d < 4; d++) {
            absent(d, 0x08, n);
            absent(d, 0x15, 0);
            absent(0x80 + d, 0x15, 0);
            check(d, 0x02, 0, -1, 0);
            check(0x80 + d, 0x02, 0, -1, 0);
        }
        CDEmu.media = 2;
        CDEmu.emulated_drive = 0;
        absent(2, 0x08, n ? 2 : 1);
        absent(2, 0x15, 0);
        if (!n) {
            absent(1, 0x08, 1);
            absent(1, 0x15, 0);
        }
        CDEmu.media = 0;
    }
    check(0xe2, 0x15, 0, -1, 0);
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-int13-dispatch-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + edd + helpers + floppy_count + dispatch + entry + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("INT 13h drive dispatch and EDD handshake: drive enumeration and dispatch cases passed")
