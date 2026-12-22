#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual INT 13h boot-catalog retrieval with mocked optical I/O."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
disk = (root / "src/disk.c").read_text()
header = (root / "src/std/disk.h").read_text()
packet = header[header.index("struct eltorito_command_s {"):
                header.index("} PACKED;", header.index("struct eltorito_command_s {")) + 9]
helper = disk[disk.index("// Common El Torito transfer checks"):
              disk.index("// Select the physical ATAPI")]
handler = helper + disk[disk.index("// El Torito 4Dh returns optical blocks"):
               disk.index("// INT 13h Fixed Disk Services Entry Point")]
handler = handler.replace("(void*)(regs->si+0)", "(void*)(uintptr_t)regs->si")
handler = handler.replace("(u32)SEGOFF_TO_FLATPTR", "(uintptr_t)SEGOFF_TO_FLATPTR")
handler = handler.replace("(u32)bounce", "(uintptr_t)bounce")
handler = handler.replace("(void*)dest", "(void*)(uintptr_t)dest")
stub = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define PACKED __attribute__((packed))
#define noinline __attribute__((noinline))
#define VAR16
#define GET_SEG(x) 0x2000
#define GET_BDA(x) (x)
#define GET_LOW(x) (x)
#define GET_GLOBAL(x) (x)
#define GET_FLATPTR(x) (x)
#define CDROM_SECTOR_SIZE 2048
#define BUILD_LOWRAM_END 0xa0000
#define EXTSTART_CD 0xe0
#define EXTTYPE_CD 2
#define CMD_READ 2
#define DISK_RET_SUCCESS 0
#define DISK_RET_EPARAM 1
#define DISK_RET_ECONTROLLER 0x20
#define DISK_RET_ENOTREADY 0xaa
struct segoff_s { u16 offset, seg; };
#define SEGOFF_TO_FLATPTR(p) ((void *)(uintptr_t)((p).seg * 16u + (p).offset))
""" + packet + r"""
_Static_assert(sizeof(struct eltorito_command_s) == 8, "packet size");
_Static_assert(offsetof(struct eltorito_command_s, data) == 2, "buffer");
_Static_assert(offsetof(struct eltorito_command_s, start) == 6, "offset");
struct bregs { u8 al, dl; u16 ds, si; int status; };
struct drive_s { u16 blksize; u64 sectors; };
struct disk_op_s { struct drive_s *drive_fl; u8 command;
                   u64 lba; u16 count; void *buf_fl; };
static struct drive_s drives[] = {{2048, 100}, {2048, 200}};
static struct drive_s *emulated_drive_gf = &drives[1], *expected_drive;
static struct { u8 media, emulated_drive; } CDEmu;
static u8 scratch[2048], *bounce_buf_fl = scratch;
static u16 mem_size_kb = 576;
static struct eltorito_command_s request;
static unsigned calls, packet_reads, fail_at, short_at, bad_record;
static u32 catalog_base = 32;
static int legacy_buffer_fits(u16 off, unsigned n)
{ return n <= 65536u - off; }
static struct drive_s *getDrive(u8 type, u8 id)
{ assert(type == EXTTYPE_CD); return id < 2 ? &drives[id] : NULL; }
static void disk_ret(struct bregs *r, int status) { r->status = status; }
static void memcpy_far(u16 ds, void *dst, u16 ss, const void *src, unsigned n)
{
    assert(ds == 0x2000 && ss == 0x1000 && (uintptr_t)src <= 0xfff8);
    assert(n == sizeof(request));
    packet_reads++;
    memcpy(dst, &request, n);
}
static int send_disk_op(struct disk_op_s *op)
{
    calls++;
    assert(op->drive_fl == expected_drive && op->command == CMD_READ);
    if (calls == 1) {
        assert(op->lba == 17 && op->count == 1 && op->buf_fl == scratch);
        memset(scratch, 0, sizeof(scratch));
        memcpy(scratch + 1, "CD001\001EL TORITO SPECIFICATION",
               sizeof("CD001\001EL TORITO SPECIFICATION"));
        scratch[bad_record == 1 ? 0 : 7] ^= !!bad_record;
        for (unsigned i = 0; i < 4; i++)
            scratch[0x47 + i] = catalog_base >> (8*i);
    } else {
        assert(calls == 2);
        assert(op->lba == (u64)catalog_base + request.start);
        assert(op->count == request.count);
        assert(op->buf_fl == SEGOFF_TO_FLATPTR(request.data));
    }
    if (calls == short_at)
        op->count = 0;
    return calls == fail_at ? 0x80 : 0;
}
"""
checks = r"""
static void run(u8 dl, u8 al, u16 si, int status, unsigned n, unsigned packets)
{
    struct bregs r = {al, dl, 0x1000, si, -1};
    struct eltorito_command_s before = request;
    u8 media = CDEmu.media, drive = CDEmu.emulated_drive;
    calls = packet_reads = 0;
    cdemu_134d(&r);
    assert(r.status == status && calls == n && packet_reads == packets);
    assert(!memcmp(&before, &request, sizeof(request)));
    assert(CDEmu.media == media && CDEmu.emulated_drive == drive);
}
int main(void)
{
    request = (struct eltorito_command_s){8, 1, {0, 0x2000}, 0};
    expected_drive = &drives[0];
    run(0xe0, 0, 0xfff8, 0, 2, 1);
    run(0xe0, 1, 0x100, 1, 0, 0);
    run(0xe0, 0, 0xfff9, 1, 0, 0);
    request.size = 7; run(0xe0, 0, 0x100, 1, 0, 1); request.size = 8;
    request.count = 0; run(0xe0, 0, 0x100, 1, 0, 1);
    request.count = 33; run(0xe0, 0, 0x100, 1, 0, 1);
    request.count = 32; run(0xe0, 0, 0x100, 0, 2, 1);
    request.data.offset = 1; run(0xe0, 0, 0x100, 1, 0, 1);
    request.count = 1; request.data.offset = 0xf800;
    run(0xe0, 0, 0x100, 0, 2, 1);
    request.data.offset++; run(0xe0, 0, 0x100, 1, 0, 1);
    request.data.offset = 0; request.data.seg = 0;
    run(0xe0, 0, 0x100, 1, 0, 1);
    request.data.seg = 0x8ff0; run(0xe0, 0, 0x100, 1, 0, 1);
    request.data.seg = 0x2000;
    run(0x80, 0, 0x100, 1, 0, 1);
    run(0xe2, 0, 0x100, 1, 0, 1);
    expected_drive = &drives[1];
    request.start = 3; request.count = 2;
    run(0xe1, 0, 0x100, 0, 2, 1);
    CDEmu.media = 2; CDEmu.emulated_drive = 0;
    run(0, 0, 0x100, 0, 2, 1);
    CDEmu.media = 4; CDEmu.emulated_drive = 0x80;
    run(0x80, 0, 0x100, 0, 2, 1);
    run(0x81, 0, 0x100, 1, 0, 1);
    CDEmu.media = 0; run(0x80, 0, 0x100, 1, 0, 1);
    request.start = 167; run(0xe1, 0, 0x100, 1, 1, 1);
    request.start = 166; run(0xe1, 0, 0x100, 0, 2, 1);
    request.start = 3;
    catalog_base = 0; run(0xe1, 0, 0x100, 1, 1, 1);
    catalog_base = 0xffffffff; run(0xe1, 0, 0x100, 1, 1, 1);
    catalog_base = 32;
    bad_record = 1; run(0xe1, 0, 0x100, 1, 1, 1);
    bad_record = 2; run(0xe1, 0, 0x100, 1, 1, 1); bad_record = 0;
    fail_at = 1; run(0xe1, 0, 0x100, 0x80, 1, 1);
    fail_at = 2; run(0xe1, 0, 0x100, 0x80, 2, 1); fail_at = 0;
    short_at = 1; run(0xe1, 0, 0x100, 0x20, 1, 1);
    short_at = 2; run(0xe1, 0, 0x100, 0x20, 2, 1); short_at = 0;
    bounce_buf_fl = NULL; run(0xe1, 0, 0x100, 0xaa, 0, 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as temp:
    c = Path(temp) / "test.c"
    exe = Path(temp) / "test"
    c.write_text(stub + handler + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall",
                    "-Wextra", "-Werror", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("El Torito 4Dh catalog retrieval passed (32 cases)")
