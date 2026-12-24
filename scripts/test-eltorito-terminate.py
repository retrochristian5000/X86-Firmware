#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual El Torito INT 13h status/termination handler."""
from pathlib import Path
import os
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "src/disk.c").read_text()
start = source.index("void\ncdemu_terminate(")
end = source.index("// Common El Torito transfer checks", start)
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define SEG_LOW 0x9000
#define GET_LOW(x) (x)
#define SET_LOW(x, v) ((x) = (v))
#define GET_BDA(x) (x)
#define SET_BDA(x, v) ((x) = (v))
#define DISK_RET_EPARAM 1
#define DISK_RET_SUCCESS 0
struct bregs { u8 al, dl; u16 ds, si; int status; };
struct __attribute__((packed)) eltorito_s { u8 size, media, emulated_drive, rest[16]; };
static struct eltorito_s CDEmu, returned;
static u16 CDEmuSavedEquipment, equipment_list_flags;
static u8 hdcount, CDEmuBootPending;
static void *emulated_drive_gf;
#define SET_FARVAR(seg, field, value) do { assert((seg) == 0x1000); \
    (void)sizeof(field); returned.emulated_drive = (value); } while (0)
static int copies;
static int legacy_buffer_fits(u16 offset, unsigned size)
{ return size <= 0x10000u - offset; }
static void set_equipment_flags(u16 mask, u16 value)
{ equipment_list_flags = (equipment_list_flags & ~mask) | value; }
static void disk_ret(struct bregs *regs, int status)
{ regs->status = status; }
static void memcpy_far(u16 ds, void *dst, u16 seg, void *src, unsigned n)
{
    assert(ds == 0x1000 && (uintptr_t)dst <= 0xffed);
    assert(seg == SEG_LOW && src == &CDEmu && n == sizeof(CDEmu));
    memcpy(&returned, src, n);
    copies++;
}
"""
checks = r"""
static void call(u8 al, u8 dl, u16 si, int expected)
{
    struct bregs regs = {al, dl, 0x1000, si, -1};
    int before = copies;
    cdemu_134b(&regs);
    assert(regs.status == expected && copies == before + !expected);
}
int main(void)
{
    // Apple Darwin boot-122 zeros its packet and checks drive/media even
    // when BIOS reports carry. An empty record must not look like drive A:.
    CDEmu = (struct eltorito_s){19, 0, 0xff, {0}};
    memset(&returned, 0, sizeof(returned));
    call(1, 0, 0x100, 1);
    assert(returned.emulated_drive == 0xff);
    // No-emulation optical status remains valid until explicit termination.
    CDEmu = (struct eltorito_s){19, 0, 0xe1, {0}};
    emulated_drive_gf = &CDEmu;
    call(1, 0xe1, 0x100, 0);
    assert(returned.emulated_drive == 0xe1 && !returned.media);
    call(1, 0, 0x100, 1);
    assert(returned.emulated_drive == 0xff);
    call(1, 0xe0, 0x100, 1);
    assert(returned.emulated_drive == 0xff);
    call(0, 0xe1, 0x100, 0);
    assert(returned.emulated_drive == 0xe1 && CDEmu.emulated_drive == 0xff);
    assert(!emulated_drive_gf && !CDEmuBootPending);
    call(1, 0xe1, 0x100, 1);
    CDEmu = (struct eltorito_s){19, 4, 0x80, {0}};
    emulated_drive_gf = &CDEmu;
    hdcount = 3;
    call(1, CDEmu.emulated_drive, 0x100, 0);
    assert(CDEmu.media == 4 && hdcount == 3 && returned.media == 4);
    call(2, 0x80, 0x100, 1);
    call(0, 0x80, 0xffee, 1);
    assert(CDEmu.media == 4 && hdcount == 3);
    call(1, 0x81, 0x100, 1);
    call(0, 0x81, 0x100, 1);
    assert(CDEmu.media == 4 && hdcount == 3);
    call(0, 0x7f, 0xffed, 0);
    assert(!CDEmu.media && hdcount == 2 && returned.media == 4);
    call(0, 0x80, 0x100, 1);
    assert(hdcount == 2 && returned.emulated_drive == 0xff);
    for (unsigned i = 0; i < 3; i++) {
        CDEmu.media = i + 1;
        CDEmu.emulated_drive = 0;
        emulated_drive_gf = &CDEmu;
        CDEmuSavedEquipment = i == 0 ? 0 : i == 1 ? 1 : 0x41;
        equipment_list_flags = 0x4241;
        call(1, CDEmu.emulated_drive, 0x100, 0);
        assert(equipment_list_flags == 0x4241);
        call(0, 1, 0x100, 1);
        assert(CDEmu.media == i + 1 && equipment_list_flags == 0x4241);
        call(0, CDEmu.emulated_drive, 0x100, 0);
        assert(!CDEmu.media && hdcount == 2);
        assert(equipment_list_flags == (0x4200 | CDEmuSavedEquipment));
    }
    CDEmu.media = 4;
    CDEmu.emulated_drive = 0x80;
    hdcount = 0;
    emulated_drive_gf = &CDEmu;
    call(0, CDEmu.emulated_drive, 0x100, 0);
    assert(!hdcount && !CDEmu.media);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as temp:
    c = Path(temp) / "test.c"
    exe = Path(temp) / "test"
    c.write_text(stub + source[start:end].replace(
        "(void*)(regs->si+0)", "(void*)(uintptr_t)(regs->si+0)") + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall",
                    "-Wextra", "-Werror", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("El Torito INT 13h termination: passed")
