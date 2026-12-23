#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise El Torito boot catalog validation and image-read completion."""

from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/cdrom.c").read_text(encoding="utf-8")
start = source.index("int\ncdrom_load_image(")
end = source.index("// check if media is present", start)

STUB = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define ASSERT32FLAT() ((void)0)
#define dprintf(...) ((void)0)
#define CDROM_SECTOR_SIZE 2048
#define CMD_READ 2
#define EXTTYPE_CD 2
#define EXTSTART_CD 0xe0
#define CONFIG_CDROM_EMU 1
#define GET_SEG(x) 0
#define DIV_ROUND_UP(n, d) (((n) + (d) - 1) / (d))
#define GET_BDA(x) (x)
#define SET_BDA(x, v) ((x) = (v))

struct drive_s { int cntl_id; u64 sectors; };
struct disk_op_s {
    struct drive_s *drive_fl;
    int command, count;
    u32 lba;
    void *buf_fl;
};
struct chs_s { u8 sptcyl, cyllow, heads; };
struct mbr_s { struct { struct chs_s last; } partitions[4]; };
static struct {
    u16 load_segment, buffer_segment, sector_count;
    u32 ilba;
    u8 controller_index, device_spec, emulated_drive, media;
    struct chs_s chs;
} CDEmu;
static struct drive_s drive = {0, 128}, *emulated_drive_gf, *cdemu_drive_gf = &drive;
static int hdcount;
static unsigned mem_size_kb = 640;
static unsigned requested_segment;
static u16 equipment_list_flags, CDEmuSavedEquipment;
static u8 FloppyCount, requested_media;
static u8 image[2 * CDROM_SECTOR_SIZE];
static int reads, measured;
static unsigned requested;
enum mode { GOOD, BAD_SUM, BAD_MEDIA, EMPTY, SHORT_RECORD,
            SHORT_CATALOG, SHORT_IMAGE, IO_ERROR, SHORT_TAIL, ZERO_CATALOG,
            OUTSIDE_CATALOG, OUTSIDE_IMAGE, WRAP_IMAGE, EFI_FIRST, FALLBACK_X86,
            FOREIGN_ONLY, BAD_SECTION_COUNT, CRITERIA, EXTENSION, NO_ENTRY,
            DEFAULT_FIRST, LAST_ENTRY };
static enum mode mode;

static int getDriveId(int type, struct drive_s *d)
{
    assert(type == EXTTYPE_CD && d == &drive);
    return 0;
}
static int scsi_is_ready(struct disk_op_s *op)
{
    assert(op->drive_fl == &drive);
    return 0;
}
static void *flatptr(unsigned seg, uintptr_t offset)
{
    if (seg == 0)
        return (void *)offset;
    assert(seg == 0x07c0 && offset == 0);
    return image;
}
#define MAKE_FLATPTR(seg, off) flatptr((seg), (uintptr_t)(off))
static void tpm_add_cdrom_catalog(void *buf, size_t size)
{
    assert(buf && size == CDROM_SECTOR_SIZE);
    measured++;
}
static void set_equipment_flags(int mask, int value)
{
    equipment_list_flags = (equipment_list_flags & ~mask) | value;
}
static int process_op(struct disk_op_s *op)
{
    assert(op->command == CMD_READ);
    u8 *buf = op->buf_fl;
    switch (reads++) {
    case 0:
        assert(op->lba == 0x11 && op->count == 1);
        if (mode == SHORT_RECORD) {
            op->count = 0;
            return 0;
        }
        memset(buf, 0, CDROM_SECTOR_SIZE);
        memcpy(buf + 1, "CD001\001EL TORITO SPECIFICATION",
               sizeof("CD001\001EL TORITO SPECIFICATION"));
        buf[0x47] = mode == ZERO_CATALOG ? 0 :
                    mode == OUTSIDE_CATALOG ? 128 : 0x20;
        return 0;
    case 1:
        assert(op->lba == 0x20 && op->count == 1);
        if (mode == SHORT_CATALOG) {
            op->count = 0;
            return 0;
        }
        memset(buf, 0, CDROM_SECTOR_SIZE);
        buf[0] = 1;
        buf[0x1c] = 0xaa;
        buf[0x1d] = 0x55;
        buf[0x1e] = 0x55;
        buf[0x1f] = 0xaa;
        if (mode == BAD_SUM)
            buf[0x1c]++;
        buf[0x20] = 0x88;
        buf[0x21] = mode == BAD_MEDIA ? 5 : requested_media;
        buf[0x22] = requested_segment;
        buf[0x23] = requested_segment >> 8;
        unsigned sectors = mode == EMPTY ? 0 : requested;
        buf[0x26] = sectors;
        buf[0x27] = sectors >> 8;
        buf[0x28] = mode == OUTSIDE_IMAGE ? 127 : 0x30;
        if (mode == WRAP_IMAGE)
            memset(buf + 0x28, 0xff, 4);
        if (mode >= EFI_FIRST) {
            // Multi-platform catalog: the default may be non-x86.
            if (mode != FALLBACK_X86 && mode != DEFAULT_FIRST) {
                buf[1] = 0xef;
                buf[0x1d] -= 0xef; // platform byte is the high checksum byte
            }
            if (mode == FALLBACK_X86)
                buf[0x20] = 0;
            buf[64] = 0x90; buf[65] = 0xef; buf[66] = 1;
            memcpy(buf + 96, buf + 32, 32);
            buf[96] = 0x88;
            buf[128] = 0x91; buf[129] = mode == FOREIGN_ONLY ? 2 : 0;
            buf[130] = mode == BAD_SECTION_COUNT ? 255 :
                       mode == LAST_ENTRY ? 59 : 1;
            unsigned entry = mode == LAST_ENTRY ? 2016 : 160;
            memcpy(buf + entry, buf + 32, 32);
            buf[entry] = mode == NO_ENTRY ? 0 : 0x88;
            buf[entry + 1] = mode == EXTENSION ? 0x20 : 0;
            buf[entry + 12] = mode == CRITERIA ? 1 : 0;
            if (mode == EFI_FIRST || mode == LAST_ENTRY || mode == FALLBACK_X86)
                buf[40] = 0x78; // The default image is deliberately wrong.
            if (mode == DEFAULT_FIRST)
                buf[entry + 8] = 0x78; // Default must take priority.
        }
        return 0;
    case 2:
        assert(op->lba == 0x30);
        if (mode == IO_ERROR)
            return 1;
        if (requested >= 4) {
            assert(op->count >= 0 && (unsigned int)op->count == requested / 4
                   && buf == image);
            memset(buf, 0x5a, op->count * CDROM_SECTOR_SIZE);
            if (mode == SHORT_IMAGE)
                op->count = 1;
            return 0;
        }
        // A sub-block image has no direct transfer.
        assert(requested && op->count == 1 && buf != image);
        memset(buf, 0x5a, CDROM_SECTOR_SIZE);
        if (mode == SHORT_TAIL)
            op->count = 0;
        return 0;
    case 3:
        assert(requested >= 4 && requested % 4);
        assert(op->lba == 0x30 + requested / 4 && op->count == 1);
        assert(buf != image + (requested / 4) * CDROM_SECTOR_SIZE);
        memset(buf, 0x5a, CDROM_SECTOR_SIZE);
        if (mode == SHORT_TAIL)
            op->count = 0;
        return 0;
    default:
        assert(0);
        return 1;
    }
}
"""

CHECKS = r"""
static void run_case(enum mode m, int status, int nreads, int nmeasures)
{
    mode = m;
    requested = 8;
    reads = measured = 0;
    memset(&CDEmu, 0, sizeof(CDEmu));
    emulated_drive_gf = NULL;
    assert(cdrom_boot(&drive) == status);
    assert(reads == nreads && measured == nmeasures);
    if (status == 0) {
        assert(CDEmu.load_segment == 0x07c0);
        assert(CDEmu.emulated_drive == EXTSTART_CD);
        assert(CDEmu.sector_count == 8 && CDEmu.media == 0);
    } else {
        assert(emulated_drive_gf == NULL);
        assert(CDEmu.sector_count == 0 && CDEmu.media == 0);
    }
}

static void run_partial(unsigned count, enum mode m)
{
    mode = m;
    requested = count;
    reads = measured = 0;
    memset(image, 0xcc, sizeof(image));
    memset(&CDEmu, 0, sizeof(CDEmu));
    emulated_drive_gf = NULL;
    assert(cdrom_boot(&drive) == (m == SHORT_TAIL ? 12 : 0));
    assert(reads == (count >= 4 ? 4 : 3) && measured == 1);
    unsigned copied = m == SHORT_TAIL ? (count / 4) * 2048 : count * 512;
    for (unsigned i = 0; i < sizeof(image); i++)
        assert(image[i] == (i < copied ? 0x5a : 0xcc));
    if (m == GOOD)
        assert(CDEmu.sector_count == count);
    else
        assert(!emulated_drive_gf && !CDEmu.sector_count);
}

static void run_emulation(u8 media, u8 floppies, u16 flags)
{
    mode = GOOD;
    requested = 8;
    requested_media = media;
    FloppyCount = floppies;
    hdcount = 2;
    equipment_list_flags = flags;
    reads = measured = 0;
    memset(&CDEmu, 0, sizeof(CDEmu));
    assert(cdrom_boot(&drive) == 0);
    assert(CDEmu.media == media && reads == 3 && measured == 1);
    if (media < 4) {
        assert(CDEmu.emulated_drive == 0 && hdcount == 2);
        assert(CDEmuSavedEquipment == (flags & 0xc1));
        assert(equipment_list_flags == ((flags & ~0xc1) |
                                       (floppies ? 0x41 : 0x01)));
    } else {
        assert(CDEmu.emulated_drive == 0x80 && hdcount == 3);
        assert(equipment_list_flags == flags);
    }
    requested_media = 0;
}

static void run_bad_range(unsigned segment, unsigned sectors, unsigned kib)
{
    mode = GOOD;
    requested = sectors;
    requested_segment = segment;
    mem_size_kb = kib;
    reads = measured = 0;
    memset(&CDEmu, 0, sizeof(CDEmu));
    emulated_drive_gf = NULL;
    assert(cdrom_boot(&drive) == 11);
    assert(reads == 2 && measured == 0 && !emulated_drive_gf);
    assert(!CDEmu.sector_count && !CDEmu.media);
    requested_segment = 0;
    mem_size_kb = 640;
}

int main(void)
{
    assert(cdrom_boot_range_valid(0x7c0, 1, 640));
    assert(cdrom_boot_range_valid(0x9fe0, 1, 640));
    assert(!cdrom_boot_range_valid(0x9fe0, 2, 640));
    run_bad_range(0x700, 1, 640);
    run_bad_range(0x9fe0, 2, 640);
    run_bad_range(0xa000, 1, 640);
    run_bad_range(0, 0xffff, 640);
    run_bad_range(0x9000, 1, 576);
    run_emulation(1, 0, 0x220);
    run_emulation(2, 1, 0x221);
    run_emulation(3, 2, 0x261);
    run_emulation(4, 2, 0x261);
    run_case(GOOD, 0, 3, 1);
    run_case(EFI_FIRST, 0, 3, 1);
    run_case(FALLBACK_X86, 0, 3, 1);
    run_case(FOREIGN_ONLY, 9, 2, 0);
    run_case(BAD_SECTION_COUNT, 9, 2, 0);
    run_case(CRITERIA, 9, 2, 0);
    run_case(EXTENSION, 9, 2, 0);
    run_case(NO_ENTRY, 9, 2, 0);
    run_case(DEFAULT_FIRST, 0, 3, 1);
    run_case(LAST_ENTRY, 0, 3, 1);
    run_case(BAD_SUM, 10, 2, 0);
    run_case(BAD_MEDIA, 11, 2, 0);
    run_case(EMPTY, 11, 2, 0);
    run_case(SHORT_RECORD, 3, 1, 0);
    run_case(SHORT_CATALOG, 7, 2, 0);
    run_case(ZERO_CATALOG, 7, 1, 0);
    run_case(OUTSIDE_CATALOG, 7, 1, 0);
    run_case(OUTSIDE_IMAGE, 12, 2, 1);
    drive.sectors = (u64)-1;
    run_case(WRAP_IMAGE, 12, 2, 1);
    drive.sectors = 128;
    run_case(SHORT_IMAGE, 12, 3, 1);
    run_case(IO_ERROR, 12, 3, 1);
    run_partial(1, GOOD);
    run_partial(2, GOOD);
    run_partial(3, GOOD);
    run_partial(5, GOOD);
    run_partial(7, GOOD);
    run_partial(1, SHORT_TAIL);
    run_partial(5, SHORT_TAIL);
    return 0;
}
"""

cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")

with tempfile.TemporaryDirectory(prefix="seabios-cdrom-handoff-") as temp:
    program = Path(temp) / "cdrom-handoff.c"
    binary = Path(temp) / "cdrom-handoff"
    header = (ROOT / "src/cdrom-boot-range.h").read_text(encoding="utf-8")
    program.write_text(STUB + header + source[start:end] + CHECKS,
                       encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

# Verify that boot registration no longer accesses removable media, and
# that the optional label lookup is only reached after opening the menu.
boot = (ROOT / "src/boot.c").read_text(encoding="utf-8")
registration = boot[boot.index("void\nboot_add_cd("):
                    boot.index("// Add a CBFS payload entry")]
assert "cdrom_media_info(" not in registration
assert "bootentry_add(IPL_TYPE_CDROM" in registration
menu = boot[boot.index("void\ninteractive_bootmenu("):
            boot.index("// BEV (Boot Execution Vector) list")]
label = menu.index("cdrom_media_info(pos->drive)")
assert menu.index("if (scan_code != menukey)") < label
assert menu.index("wait_threads();") < label
assert menu.index("maxmenu >= ARRAY_SIZE(menuchars)") < label
assert menu.index("pos->type == IPL_TYPE_CDROM") < label
assert menu.index("PF_QEMU", menu.index("pos->type == IPL_TYPE_CDROM")) < label
assert "free(labelled);" in menu[label:]
assert "buffer[40 + 32] = 0;" in source[end:]
assert "if (volume)\n        nullTrailingSpace(volume);" in source[end:]

print("SeaBIOS El Torito handoff: boot range and read completion cases passed; lazy menu labels checked")
# Execute the optional menu-label path as well as checking its call site.
LABEL_STUB = r"""
#include <assert.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8;
typedef uint32_t u32;
#define ASSERT32FLAT() ((void)0)
#define CDROM_SECTOR_SIZE 2048
#define CMD_READ 2
struct drive_s { int unused; };
struct disk_op_s {
    struct drive_s *drive_fl;
    int command, count;
    u32 lba;
    void *buf_fl;
};
static struct drive_s drive;
static unsigned pvd_lba, stop_lba, short_lba, reads;
static int invalid, busy, bad_boot;
static int scsi_is_ready_now(struct disk_op_s *op)
{
    assert(op->drive_fl == &drive);
    return busy;
}
#define malloc_tmp malloc
static char *znprintf(unsigned size, const char *fmt, ...)
{
    char *s = malloc(size);
    assert(s);
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(s, size, fmt, ap);
    va_end(ap);
    return s;
}
static void nullTrailingSpace(char *s)
{
    size_t n = strlen(s);
    while (n && s[n - 1] == ' ')
        s[--n] = 0;
}
static void descriptor(u8 *buf, unsigned lba)
{
    memset(buf, 0, CDROM_SECTOR_SIZE);
    memcpy(buf + 1, "CD001\001", 6);
    if (lba == 17) {
        memcpy(buf + 7, "EL TORITO SPECIFICATION", 23);
        buf[7] ^= bad_boot;
    } else if (lba == stop_lba) {
        buf[0] = 255;
        if (invalid)
            buf[1] = 'X';
    } else if (lba == pvd_lba) {
        buf[0] = 1;
        memset(buf + 40, ' ', 32);
        memcpy(buf + 40, "BOOT_DISC", 9);
        buf[72] = 'X'; // Outside the 32-byte volume identifier.
    } else {
        buf[0] = 2;
    }
}
static int process_op(struct disk_op_s *op)
{
    assert(op->command == CMD_READ && op->drive_fl == &drive);
    assert(op->lba <= 63);
    if (!reads)
        assert(op->lba == 16 && op->count == 2);
    else
        assert(op->lba == 17 + reads && op->count == 1);
    reads++;
    if (op->lba == short_lba) {
        op->count = 0;
        return 0;
    }
    for (int i = 0; i < op->count; i++)
        descriptor((u8 *)op->buf_fl + i * CDROM_SECTOR_SIZE, op->lba + i);
    return 0;
}
"""
LABEL_CHECKS = r"""
static void run(unsigned pvd, unsigned stop, int expected, unsigned count)
{
    pvd_lba = pvd;
    stop_lba = stop;
    reads = 0;
    char *label = cdrom_media_info(&drive);
    assert(!!label == expected && reads == count);
    if (label)
        assert(!strcmp(label, "BOOT_DISC"));
    free(label);
}
int main(void)
{
    run(16, 18, 1, 1);
    for (unsigned pvd = 18; pvd <= 63; pvd++)
        run(pvd, pvd + 1, 1, pvd - 16);
    run(64, 65, 0, 47);
    run(20, 16, 0, 1);
    run(20, 19, 0, 3);
    invalid = 1; run(20, 18, 0, 2); invalid = 0;
    short_lba = 18; run(20, 21, 0, 2); short_lba = 0;
    bad_boot = 1; run(16, 18, 0, 1); bad_boot = 0;
    busy = 1; run(16, 18, 0, 0);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-iso9660-label-") as temp:
    program = Path(temp) / "label.c"
    binary = Path(temp) / "label"
    program.write_text(LABEL_STUB + source[end:] + LABEL_CHECKS,
                       encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("ISO 9660 menu labels: 54 descriptor sequence and read failure checks passed")
