#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual INT 13h AH=08h geometry packing and error handling."""
from pathlib import Path
import shutil
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/disk.c").read_text()
body = src[src.index("static void noinline\ndisk_1308("):
           src.index("// initialize drive parameters")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define noinline
#define EXTSTART_HD 0x80
#define EXTSTART_CD 0xe0
#define CONFIG_CDROM_EMU 1
#define SEG_BIOS 0xf000
#define DISK_RET_EPARAM 1
#define DISK_RET_SUCCESS 0
#define GET_GLOBAL(x) (x)
#define GET_LOW(x) (x)
#define GET_FLATPTR(x) (x)
#define GET_BDA(x) (x)
struct chs_s { u16 cylinder, head, sector; };
struct drive_s { struct chs_s lchs; u8 floppy_type; };
struct bregs { u8 al, ah, ch, cl, dh, dl; u16 bx, es, di; int cf; };
static u8 FloppyCount = 2, hdcount = 2;
static struct { u8 media, emulated_drive; } CDEmu;
static struct drive_s *cdemu_drive_gf;
static u8 diskette_param_table2[11];
static u8 status_drive;
static struct chs_s getLCHS(struct drive_s *d) { return d->lchs; }
static void disk_ret(struct bregs *r, int status)
{
    status_drive = r->dl;
    r->ah = status;
    r->cf = !!status;
}
"""
checks = r"""
static void check(u8 drive, u16 c, u16 h, u16 s, int success,
                  unsigned maxc, unsigned count)
{
    struct drive_s d = {{c, h, s}, 4};
    struct bregs r = {0xa5, 8, 0xa5, 0x5a, 0x7e, drive,
                      0x1234, 0x4567, 0x89ab, 1};
    cdemu_drive_gf = CDEmu.media && drive == CDEmu.emulated_drive ? &d : 0;
    disk_1308(&r, &d);
    assert(status_drive == drive && r.cf == !success);
    assert(r.ah == (success ? DISK_RET_SUCCESS : DISK_RET_EPARAM));
    if (!success) {
        assert(r.al == 0xa5 && r.ch == 0xa5 && r.cl == 0x5a);
        assert(r.dh == 0x7e && r.dl == drive);
        assert(r.bx == 0x1234 && r.es == 0x4567 && r.di == 0x89ab);
        return;
    }
    assert(r.al == 0 && r.dl == count);
    assert((unsigned)(r.ch | ((r.cl & 0xc0) << 2)) == maxc);
    assert((r.cl & 0x3f) == s && r.dh == h - 1);
    if (drive < EXTSTART_HD) {
        assert(r.bx == (cdemu_drive_gf ? CDEmu.media * 2 : 4));
        assert(r.es == SEG_BIOS);
        assert(r.di == (u16)(uintptr_t)diskette_param_table2);
    } else {
        assert(r.bx == 0x1234 && r.es == 0x4567 && r.di == 0x89ab);
    }
}
int main(void)
{
    check(0x00, 80, 2, 18, 1, 79, 2);
    check(0x01, 40, 2, 9, 1, 39, 2);
    check(0x80, 1, 1, 1, 1, 0, 2);
    check(0x81, 2, 16, 63, 1, 0, 2);
    check(0x80, 258, 16, 63, 1, 256, 2);
    check(0x81, 1024, 256, 63, 1, 1022, 2);
    check(0x00, 1024, 2, 18, 1, 1023, 2);
    check(0xe0, 80, 2, 18, 0, 0, 0);
    static const u16 bad[][3] = {
        {0, 16, 63}, {1025, 16, 63}, {80, 0, 18},
        {80, 257, 18}, {80, 2, 0}, {80, 2, 64},
        {65535, 65535, 65535}
    };
    for (unsigned i = 0; i < sizeof(bad)/sizeof(*bad); i++) {
        check(0x80, bad[i][0], bad[i][1], bad[i][2], 0, 0, 0);
        check(0x01, bad[i][0], bad[i][1], bad[i][2], 0, 0, 0);
    }
    CDEmu.media = 2;
    CDEmu.emulated_drive = 0;
    check(0x00, 80, 2, 18, 1, 79, 2);
    check(0x81, 1024, 16, 63, 1, 1022, 2);
    CDEmu.media = 4;
    CDEmu.emulated_drive = 0x80;
    check(0x81, 1024, 16, 63, 1, 1022, 3);
    check(0x01, 80, 2, 18, 1, 79, 2);
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-int13-geometry-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + body + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-pointer-to-int-cast", str(source), "-o", str(binary)],
                   check=True)
    subprocess.run([str(binary)], check=True)
print("INT 13h AH=08h geometry: 26 cases passed")
