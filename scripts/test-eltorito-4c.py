#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual El Torito 4Ah/4Ch with mocked optical I/O and bootstrap."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
disk = (root / "src/disk.c").read_text()
header = (root / "src/std/disk.h").read_text()
packet = header[header.index("struct eltorito_s {"):
                header.index("} PACKED;", header.index("struct eltorito_s {")) + 9]
stop = disk[disk.index("void\ncdemu_terminate("):
            disk.index("// ElTorito - Terminate disk emu")]
handler = disk[disk.index("// Common El Torito transfer checks"):
               disk.index("\n/****************************************************************\n * Entry points")]
handler = handler.replace("(void*)(regs->si+0)", "(void*)(uintptr_t)regs->si")
handler = handler.replace("(u32)bounce", "(uintptr_t)bounce")
stub = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <setjmp.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define PACKED __attribute__((packed))
#define noinline __attribute__((noinline))
#define __noreturn __attribute__((noreturn))
#define CONFIG_CDROM_BOOT 1
#define BUILD_MAX_EXTDRIVE 16
#define BUILD_LOWRAM_END 0xa0000
#define EXTSTART_HD 0x80
#define EXTSTART_CD 0xe0
#define EXTTYPE_CD 2
#define DTYPE_ATA_ATAPI 0x21
#define DISK_SECTOR_SIZE 512
#define CDROM_SECTOR_SIZE 2048
#define CMD_READ 2
#define DISK_RET_SUCCESS 0
#define DISK_RET_EPARAM 1
#define DISK_RET_ECONTROLLER 0x20
#define SEG_LOW 0x9000
#define GET_SEG(x) 0x2000
#define GET_BDA(x) (x)
#define SET_BDA(x, v) ((x) = (v))
#define GET_GLOBAL(x) (x)
#define GET_FLATPTR(x) (x)
#define GET_LOW(x) (x)
#define SET_LOW(x, v) ((x) = (v))
""" + packet + r"""
_Static_assert(sizeof(struct eltorito_s) == 19, "packet size");
_Static_assert(offsetof(struct eltorito_s, chs.cyllow) == 16, "CH");
_Static_assert(offsetof(struct eltorito_s, chs.sptcyl) == 17, "CL");
_Static_assert(offsetof(struct eltorito_s, chs.heads) == 18, "DH");
struct bregs { u8 al; u16 ds, si; int status; };
struct drive_s { u8 type; u32 cntl_id; };
struct disk_op_s { struct drive_s *drive_fl; u8 command; u32 lba;
                   u16 count; void *buf_fl; };
static struct drive_s drives[] = {{DTYPE_ATA_ATAPI, 0}, {DTYPE_ATA_ATAPI, 3}};
static struct drive_s *cdemu_drive_gf = &drives[0], *emulated_drive_gf;
static u8 *bounce_buf_fl = (void *)(uintptr_t)0x8f000;
static struct eltorito_s CDEmu, request;
static u16 CDEmuSavedEquipment, equipment_list_flags, mem_size_kb = 576;
static u8 CDEmuBootPending, FloppyCount, hdcount = 2;
static unsigned reads, read_error, short_read, disabled;
static u32 expected_lba;
static jmp_buf boot;
static int legacy_buffer_fits(u16 off, unsigned n) { return n <= 65536u - off; }
static void set_equipment_flags(u16 mask, u16 val)
{ equipment_list_flags = (equipment_list_flags & ~mask) | val; }
static struct drive_s *getDrive(int type, int i)
{ assert(type == EXTTYPE_CD); return i < 2 ? &drives[i] : NULL; }
static void memcpy_far(u16 dseg, void *dest, u16 sseg, const void *src,
                       unsigned n)
{
    assert(n == sizeof(request));
    if (dseg == SEG_LOW) {
        assert(dest == &CDEmu && sseg == 0x2000);
        memcpy(dest, src, n);
    } else {
        assert(dseg == 0x2000 && sseg == 0x1000);
        assert((uintptr_t)src <= 0xffed);
        memcpy(dest, &request, n);
    }
}
static int send_disk_op(struct disk_op_s *op)
{
    reads++;
    assert(op->command == CMD_READ && op->count == 1);
    assert(op->lba == (expected_lba ? expected_lba : request.ilba)
           && op->buf_fl == bounce_buf_fl);
    assert(op->drive_fl == &drives[1]);
    if (short_read)
        op->count = 0;
    return read_error ? DISK_RET_ECONTROLLER : 0;
}
static void disk_ret(struct bregs *regs, int status) { regs->status = status; }
static void irq_disable(void) { disabled++; }
void __noreturn entry_19(void) { longjmp(boot, 1); }
"""
checks = r"""
static void call(u8 al, u16 si, int want)
{
    struct bregs regs = {al, 0x1000, si, -1};
    unsigned before = disabled;
    if (setjmp(boot) == 0) {
        cdemu_134c(&regs);
        assert(want && regs.status == want && disabled == before);
    } else {
        assert(!want && disabled == before + 1 && CDEmuBootPending);
    }
}
static void call4a(u8 al, u16 si, int want)
{
    struct bregs regs = {al, 0x1000, si, -1};
    unsigned before = disabled;
    assert(setjmp(boot) == 0);
    cdemu_134a(&regs);
    assert(regs.status == want && disabled == before);
}

static void check4a(void)
{
    request = (struct eltorito_s){.size = 19, .media = 2,
        .emulated_drive = 0, .controller_index = 1, .ilba = 42,
        .device_spec = 1, .load_segment = 0xffff, .sector_count = 0xffff,
        .buffer_segment = 0xffff};
    unsigned before = reads;
    call4a(1, 0x100, 1);
    call4a(0, 0xffee, 1);
    request.size = 18; call4a(0, 0x100, 1); request.size = 19;
    request.media = 0; call4a(0, 0x100, 1); request.media = 2;
    request.emulated_drive = 1; call4a(0, 0x100, 1); request.emulated_drive = 0;
    request.controller_index = 2; call4a(0, 0x100, 1); request.controller_index = 1;
    request.device_spec = 2; call4a(0, 0x100, 1); request.device_spec = 1;
    request.ilba = UINT32_MAX; call4a(0, 0x100, 1); request.ilba = 42;
    assert(reads == before && !CDEmu.media && hdcount == 2);

    static const u32 last[] = {599, 719, 1439};
    equipment_list_flags = 0x220;
    CDEmuBootPending = 1;
    for (unsigned media = 1; media <= 3; media++) {
        request.media = media;
        expected_lba = request.ilba + last[media - 1];
        call4a(0, 0x100, 0);
        assert(CDEmu.media == media && emulated_drive_gf == &drives[1]);
        assert(CDEmu.chs.cyllow == 79 && CDEmu.chs.heads == 1);
        assert(CDEmu.chs.sptcyl == (media == 1 ? 15 : media == 2 ? 18 : 36));
        assert(!CDEmu.load_segment && !CDEmu.sector_count && !CDEmu.buffer_segment);
        assert(!CDEmuBootPending && equipment_list_flags == 0x221);
        assert(hdcount == 2);
    }
    struct eltorito_s old = CDEmu;
    request.media = 4; request.emulated_drive = 0x80;
    request.chs.cyllow = 1; request.chs.heads = 15; request.chs.sptcyl = 63;
    expected_lba = request.ilba + 503;
    read_error = 1; call4a(0, 0x100, 0x20); read_error = 0;
    short_read = 1; call4a(0, 0x100, 0x20); short_read = 0;
    assert(!memcmp(&old, &CDEmu, sizeof(old)) && equipment_list_flags == 0x221);
    assert(hdcount == 2 && !CDEmuBootPending);
    call4a(0, 0x100, 0);
    assert(CDEmu.media == 4 && hdcount == 3 && equipment_list_flags == 0x220);
    call4a(0, 0x100, 0);
    assert(hdcount == 3);
    cdemu_terminate();
    assert(!CDEmu.media && hdcount == 2);
    expected_lba = 0;
}

int main(void)
{
    request = (struct eltorito_s){.size = 19, .media = 0,
        .emulated_drive = 0xe1, .controller_index = 1, .ilba = 42,
        .device_spec = 1, .sector_count = 4};
    call(1, 0x100, 1);
    call(0, 0xffee, 1);
    request.size = 18; call(0, 0x100, 1); request.size = 19;
    request.sector_count = 0; call(0, 0x100, 1); request.sector_count = 4;
    request.ilba = UINT32_MAX; request.sector_count = 5;
    call(0, 0x100, 1); request.ilba = 42; request.sector_count = 4;
    request.emulated_drive = 0xe0; call(0, 0x100, 1);
    request.emulated_drive = 0xe1;
    request.controller_index = 0; call(0, 0x100, 1);
    request.controller_index = 1;
    request.load_segment = 0x600; call(0, 0x100, 1);
    request.load_segment = 0x8ff0; call(0, 0x100, 1);
    request.load_segment = 0x8f00; call(0, 0x100, 1);
    request.load_segment = 0;
    assert(!reads && !CDEmuBootPending);
    read_error = 1; call(0, 0x100, 0x20); read_error = 0;
    short_read = 1; call(0, 0x100, 0x20); short_read = 0;
    assert(!CDEmuBootPending && !CDEmu.media && hdcount == 2);
    call(0, 0xffed, 0);
    assert(CDEmu.load_segment == 0x7c0 && CDEmu.emulated_drive == 0xe1);
    assert(emulated_drive_gf == &drives[1] && !CDEmu.media);
    CDEmuBootPending = 0;
    request.sector_count = 33;
    call(0, 0x100, 0);
    assert(CDEmu.sector_count == 33 && CDEmuBootPending);
    CDEmuBootPending = 0;
    request.media = 2; request.emulated_drive = 0; request.sector_count = 1;
    equipment_list_flags = 0x220;
    call(0, 0x100, 0);
    assert(CDEmu.media == 2 && CDEmu.chs.sptcyl == 18);
    assert(CDEmu.chs.cyllow == 79 && CDEmu.chs.heads == 1);
    assert(equipment_list_flags == 0x221 && hdcount == 2);
    CDEmuBootPending = 0;
    request.media = 4; request.emulated_drive = 0x80;
    request.chs.sptcyl = 63; request.chs.heads = 15;
    read_error = 1; call(0, 0x100, 0x20); read_error = 0;
    assert(CDEmu.media == 2 && equipment_list_flags == 0x221 && hdcount == 2);
    call(0, 0x100, 0);
    assert(CDEmu.media == 4 && equipment_list_flags == 0x220 && hdcount == 3);
    CDEmuBootPending = 0;
    call(0, 0x100, 0);
    assert(hdcount == 3);
    cdemu_terminate();
    assert(!CDEmu.media && hdcount == 2);
    check4a();
    return 0;
}
"""
with tempfile.TemporaryDirectory() as temp:
    c = Path(temp) / "test.c"
    exe = Path(temp) / "test"
    c.write_text(stub + stop + handler + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall",
                    "-Wextra", "-Werror", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("El Torito 4Ah emulation and 4Ch boot packet validation passed")
