#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check both CD boot paths through the shared measured handoff."""
from pathlib import Path
import os
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "src/boot.c").read_text()
entry = source[source.index("static void\ncall_boot_entry("):
               source.index("// Recover an MBR read")]
helper = source[source.index("// Measure and enter a CD boot image"):
                source.index("// Load the default CD image.")]
normal = source[source.index("static void\nboot_cdrom("):
                source.index("// Boot from a CBFS payload")]
alternate = source[source.index("void VISIBLE32FLAT\nhandle_19(void)"):]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define noinline __attribute__((noinline))
#define VISIBLE32FLAT
#define CONFIG_CDROM_BOOT 1
#define CONFIG_CDROM_EMU 1
#define F_IF 0x200
#define DISK_SECTOR_SIZE 512
#define CDROM_SECTOR_SIZE 2048
#define dprintf(...) ((void)0)
#define debug_enter(...) ((void)0)
struct segoff_s { u16 seg, offset; };
#define SEGOFF(s, o) ((struct segoff_s){(s), (o)})
struct bregs { u16 flags, ax; u8 dl; struct segoff_s code; };
struct drive_s { int unused; };
static struct { u16 load_segment, sector_count; u8 emulated_drive; u32 ilba; } CDEmu;
static u8 image[8192], bounce_buf_fl[2048], CDEmuBootPending;
static struct drive_s *emulated_drive_gf;
static int remaining_reads, remaining_failure;
static int BootSequence, measurements, entries, terminations, fallbacks, failed;
static struct segoff_s expected;
static void *SEGOFF_TO_FLATPTR(struct segoff_s so)
{
    assert((unsigned)so.seg * 16 + so.offset == (unsigned)CDEmu.load_segment * 16);
    return image;
}
#define MAKE_FLATPTR(s,o) SEGOFF_TO_FLATPTR(SEGOFF(s,o))
static int cdrom_boot(struct drive_s *drive) { assert(drive); return failed; }
static void tpm_add_cdrom(u8 drive, void *buf, unsigned len)
{
    assert(drive == CDEmu.emulated_drive && buf == image && len == 512);
    assert(!entries && !measurements++);
}
static void farcall16(struct bregs *br)
{
    assert(measurements == 1 && !entries++);
    assert(br->code.seg == expected.seg && br->code.offset == expected.offset);
    assert(br->dl == CDEmu.emulated_drive && br->ax == 0xaa55 && br->flags == F_IF);
}
static int cdrom_load_image(struct drive_s *drive, u32 lba, u16 sectors,
                             void *dest, u8 *scratch)
{
    assert(drive == emulated_drive_gf && lba == 43 && sectors == 5);
    assert(dest == image + 2048 && scratch == bounce_buf_fl);
    remaining_reads++;
    if (remaining_failure)
        return -1;
    memset(dest, 0x5a, sectors * 512);
    return 0;
}
static void cdemu_terminate(void) { terminations++; }
static void do_boot(int seq) { assert(!seq && !BootSequence); fallbacks++; }
"""
checks = r"""
int main(void)
{
    struct drive_s drive = {0};
    CDEmu.load_segment = 0x07c0;
    CDEmu.emulated_drive = 0xe0;
    expected = SEGOFF(0, 0x7c00);
    boot_cdrom(&drive);
    assert(measurements == 1 && entries == 1);
    entries = measurements = 0;
    failed = 12;
    boot_cdrom(&drive);
    assert(!measurements && !entries);
    failed = 0;
    CDEmu.load_segment = 0x1234;
    expected = SEGOFF(0x1000, 0x2340);
    boot_cdrom(&drive);
    assert(measurements == 1 && entries == 1);
    entries = measurements = 0;
    CDEmuBootPending = 1;
    CDEmu.sector_count = 4;
    CDEmu.emulated_drive = 0x80;
    expected = SEGOFF(0x1234, 0);
    memset(bounce_buf_fl, 0xa5, sizeof(bounce_buf_fl));
    handle_19();
    assert(!CDEmuBootPending && measurements == 1 && entries == 1);
    assert(!memcmp(image, bounce_buf_fl, sizeof(bounce_buf_fl)));
    assert(terminations == 1 && fallbacks == 1);
    entries = measurements = 0;
    CDEmuBootPending = 1;
    CDEmu.sector_count = 9;
    CDEmu.ilba = 42;
    emulated_drive_gf = &drive;
    memset(image, 0xcc, sizeof(image));
    handle_19();
    assert(!CDEmuBootPending && entries == 1 && remaining_reads == 1);
    assert(!memcmp(image, bounce_buf_fl, sizeof(bounce_buf_fl)));
    for (unsigned i = 2048; i < sizeof(image); i++)
        assert(image[i] == (i < 9 * 512 ? 0x5a : 0xcc));
    entries = measurements = 0;
    CDEmuBootPending = 1;
    remaining_failure = 1;
    handle_19();
    assert(!measurements && !entries && remaining_reads == 2 && fallbacks == 3);
    handle_19();
    assert(!measurements && !entries && fallbacks == 4);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + entry + helper + normal + alternate + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall",
                    "-Wextra", "-Werror", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("SeaBIOS shared CD boot handoff: 7 cases passed")
