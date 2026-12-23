#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual INT 13h AH=08h geometry and AH=15h capacity."""
from pathlib import Path
import shutil
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/disk.c").read_text()
body = src[src.index("static int\nlegacy_chs_valid("):
           src.index("// initialize drive parameters")]
body += src[src.index("static void noinline\ndisk_1315("):
            src.index("static void\ndisk_1316(")]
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
#define DTYPE_FLOPPY 0x10
#define TRANSLATION_HOST 4
#define DTYPE_ATA 0x20
#define EXTTYPE_HD 1
#define CONFIG_AMI_BIOS_EXTENSIONS 1
struct segoff_s { u16 offset, seg; };
#define GET_IVT(v) ((struct segoff_s){ (v) == 0x41 ? 0x20 : 0x30, 0x9fc0 })
#define SEG_BIOS 0xf000
#define DISK_RET_EPARAM 1
#define DISK_RET_SUCCESS 0
#define GET_GLOBAL(x) (x)
#define GET_LOW(x) (x)
#define GET_FLATPTR(x) (x)
#define GET_BDA(x) (x)
struct chs_s { u16 cylinder, head, sector; };
struct drive_s { struct chs_s lchs; u8 floppy_type, type, translation; };
struct bregs {
    u8 al, ah;
    union { struct { u8 cl, ch; }; u16 cx; };
    union { struct { u8 dl, dh; }; u16 dx; };
    u16 bx, es, di;
    int cf;
};
static u8 FloppyCount = 2, hdcount = 2;
static struct { u8 media, emulated_drive; } CDEmu;
static struct drive_s *cdemu_drive_gf;
static struct drive_s *mapped[2];
static struct drive_s *getDrive(u8 type, u8 id)
{
    assert(type == EXTTYPE_HD && id < 2);
    return mapped[id];
}
struct floppy_ext_dbt_s {
    struct { u8 specify1, specify2, shutoff_ticks, bps_code, sectors,
             interblock_len, data_len, gap_len, fill_byte, settle_time,
             startup_time; } dbt;
    u8 max_track, data_rate, drive_type;
};
#define VARFSEG
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define FLOPPY_PARAM_TYPES 9
extern struct floppy_ext_dbt_s diskette_param_tables[FLOPPY_PARAM_TYPES];
static u8 status_drive, status_code;
static int floppy_has_changeline(u8 type) { return type >= 2 && type <= 5; }
static struct chs_s getLCHS(struct drive_s *d) { return d->lchs; }
static void disk_ret(struct bregs *r, int status)
{
    status_drive = r->dl;
    status_code = status;
    r->ah = status;
    r->cf = !!status;
}
"""
checks = r"""
static void check(u8 drive, u16 c, u16 h, u16 s, int success,
                  unsigned maxc, unsigned count)
{
    struct drive_s d = {{c, h, s}, 4, DTYPE_FLOPPY, 0};
    struct bregs r = {.al = 0xa5, .ah = 8, .ch = 0xa5, .cl = 0x5a,
                      .dh = 0x7e, .dl = drive, .bx = 0x1234,
                      .es = 0x4567, .di = 0x89ab, .cf = 1};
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
        u8 type = cdemu_drive_gf ? (CDEmu.media == 3 ? 5 : CDEmu.media * 2) : 4;
        assert(r.bx == type);
        assert(r.es == SEG_BIOS);
        assert(r.di == (u16)(uintptr_t)&diskette_param_tables[type]);
    } else {
        assert(r.bx == 0x1234 && r.es == 0x4567 && r.di == 0x89ab);
    }
}
static void check_capacity_translation(u8 drive, u16 c, u16 h, u16 s,
                                       int valid, u8 translation)
{
    struct drive_s d = {{c, h, s}, 0, 0, translation};
    struct bregs geo = {.ah = 8, .dl = drive, .cf = 1};
    struct bregs size = {.ah = 0x15, .cx = 0x1234, .dl = drive,
                         .dh = 0xab, .cf = 1};
    u16 old_dx = size.dx;
    cdemu_drive_gf = CDEmu.media && drive == CDEmu.emulated_drive ? &d : 0;
    disk_1308(&geo, &d);
    assert(geo.cf == !valid);
    disk_1315(&size, &d);
    assert(status_drive == drive && size.cf == !valid);
    if (!valid) {
        assert(size.ah == DISK_RET_EPARAM && status_code == DISK_RET_EPARAM);
        assert(size.cx == 0x1234 && size.dx == old_dx);
        return;
    }
    assert(size.ah == 3 && status_code == DISK_RET_SUCCESS);
    u32 visible_c = (geo.ch | ((geo.cl & 0xc0) << 2)) + 1;
    u32 expected = visible_c * (geo.dh + 1) * (geo.cl & 0x3f);
    u32 actual = ((u32)size.cx << 16) | size.dx;
    assert(actual == expected && actual != 0);
    assert(visible_c == (u32)(cdemu_drive_gf || c == 1
                            || translation == TRANSLATION_HOST ? c : c - 1));
}
static void check_capacity(u8 drive, u16 c, u16 h, u16 s, int valid)
{
    check_capacity_translation(drive, c, h, s, valid, 0);
}
static void check_type(u8 drive, u8 type, u8 floppy_type, u8 expected)
{
    struct drive_s d = {{0, 0, 0}, floppy_type, type, 0};
    struct bregs r = {.ah = 0x15, .cx = 0x1234, .dl = drive,
                      .dh = 0xab, .cf = 1};
    u16 old_dx = r.dx;
    disk_1315(&r, &d);
    assert(r.ah == expected && !r.cf && status_code == DISK_RET_SUCCESS);
    assert(r.cx == 0x1234 && r.dx == old_dx && status_drive == drive);
}
static void check_ami_fdpt(void)
{
    struct drive_s d[3] = {
        {{64, 16, 63}, 0, DTYPE_ATA, 0},
        {{64, 16, 63}, 0, DTYPE_ATA, 0},
        {{64, 16, 63}, 0, DTYPE_ATA, 0}
    };
    mapped[0] = &d[0];
    mapped[1] = &d[1];
    for (int i = 0; i < 3; i++) {
        struct bregs r = {.ah = 8, .dl = 0x80 + i, .cf = 1};
        disk_1308(&r, &d[i]);
        assert(!r.cf);
        assert(r.es == (i < 2 ? 0x9fc0 : 0));
        assert(r.di == (i == 0 ? 0x20 : i == 1 ? 0x30 : 0));
    }
    mapped[0] = mapped[1] = 0;
}
int main(void)
{
    check_ami_fdpt();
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
    CDEmu.media = 1;
    check(0x00, 80, 2, 15, 1, 79, 2);
    CDEmu.media = 3;
    check(0x00, 80, 2, 36, 1, 79, 2);
    CDEmu.media = 4;
    CDEmu.emulated_drive = 0x80;
    hdcount = 3; // Includes the emulated disk, as set by cdrom_boot().
    check(0x80, 1024, 16, 63, 1, 1023, 3);
    check(0x81, 1024, 16, 63, 1, 1022, 3);
    check(0x01, 80, 2, 18, 1, 79, 2);
    check_capacity(0x80, 1024, 16, 63, 1);
    CDEmu.media = 0;
    hdcount = 2;
    for (unsigned i = 0; i < sizeof(bad)/sizeof(*bad); i++)
        check_capacity(0x80, bad[i][0], bad[i][1], bad[i][2], 0);
    check_capacity(0x80, 1, 1, 1, 1);
    check_capacity(0x81, 1, 16, 63, 1);
    check_capacity(0x80, 2, 16, 63, 1);
    check_capacity(0x81, 258, 16, 63, 1);
    check_capacity(0x80, 1024, 256, 63, 1);
    /* Every explicitly supplied cylinder remains addressable to LILO. */
    for (u16 c = 1; c <= 1024; c++) {
        check_capacity_translation(0x80, c, 16, 63, 1, TRANSLATION_HOST);
        check_capacity_translation(0x81, c, 255, 63, 1, TRANSLATION_HOST);
    }
    check_type(0, DTYPE_FLOPPY, 1, 1);
    check_type(1, DTYPE_FLOPPY, 2, 2);
    check_type(1, DTYPE_FLOPPY, 5, 2);
    check_type(0, 0, 4, 1);
    check_type(0xe0, 0, 4, 1);
    /* The BIOS parameter table is selected by drive type, not a single
     * 1.44 MB table. Values from National PC87306 data sheet Table 4-2. */
    const u8 spt[] = {0,9,15,9,18,36,8,9,8};
    const u8 track[] = {0,39,79,79,79,79,39,39,39};
    const u8 rate[] = {0,1,0,2,0,3,2,1,2};
    const u8 gap[] = {0,0x2a,0x1b,0x1b,0x1b,0x1b,0x2a,0x2a,0x2a};
    const u8 fmt[] = {0,0x50,0x54,0x50,0x6c,0x53,0x50,0x50,0x50};
    for (u8 type = 1; type < FLOPPY_PARAM_TYPES; type++) {
        struct drive_s d = {{track[type] + 1, 2, spt[type]}, type, DTYPE_FLOPPY, 0};
        struct bregs r = {.ah = 8, .dl = 0, .cf = 1};
        disk_1308(&r, &d);
        struct floppy_ext_dbt_s *t = &diskette_param_tables[type];
        assert(!r.cf && r.bx == type && r.es == SEG_BIOS);
        assert(r.di == (u16)(uintptr_t)t);
        assert(t->dbt.sectors == spt[type] && t->dbt.bps_code == 2);
        assert(t->max_track == track[type] && t->data_rate == rate[type]);
        assert(t->dbt.interblock_len == gap[type] && t->dbt.gap_len == fmt[type]);
        assert(t->drive_type == type);
    }
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-int13-geometry-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    floppy = (Path(__file__).resolve().parents[1] / "src/hw/floppy.c").read_text()
    # Definitions used by the table precede it in the actual driver.
    params = floppy[floppy.index("#define FLOPPY_SIZE_CODE"):
                    floppy.index("struct floppyinfo_s")]
    source.write_text(stub + params + body + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-pointer-to-int-cast", str(source), "-o", str(binary)],
                   check=True)
    subprocess.run([str(binary)], check=True)
print("INT 13h AH=08h geometry and AH=15h capacity/type: legacy and AMI cases passed")
