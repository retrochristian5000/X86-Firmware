#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test actual extended INT 13h request validation with mocked far memory."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
disk = (root / "src/disk.c").read_text()
start = disk.index("static void noinline\nextended_access(")
end = disk.index("\n\n/****************************************************************", start)
program = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define noinline
#define DISK_RET_SUCCESS 0
#define DISK_RET_EPARAM 1
#define DISK_RET_EWRITEPROTECT 3
#define CMD_READ 2
#define CMD_WRITE 3
#define CMD_VERIFY 4
#define CMD_SEEK 7
#define EXTSTART_CD 0xe0
#define CDROM_DRIVERS 1
#define DISK_RET_ECHANGED 0x06
struct segoff_s {
    union { struct { u16 offset, seg; }; u32 segoff; };
};
struct __attribute__((packed)) int13ext_s {
    u8 size, reserved;
    u16 count;
    struct segoff_s data;
    u64 lba;
};
struct bregs { u16 si, ds; u8 dl, al; int status; };
struct drive_s { u64 sectors; };
struct disk_op_s {
    u64 lba; u16 command, count;
    struct drive_s *drive_fl;
    void *buf_fl;
};
static unsigned reads, writes, calls;
static int backend_status;
static u64 capacity = 100, expected_lba;
static u16 backend_count;
static struct int13ext_s packet;
/* Recover the field offset without dereferencing the synthetic far pointer. */
#define GET_FARVAR(seg, field) ({ typeof(field) value; reads++; \
    memcpy(&value, (char *)&packet + ((uintptr_t)&(field) - packet_offset), \
           sizeof(value)); value; })
#define SET_FARVAR(seg, field, value) do { writes++; \
    typeof(field) copy = (value); \
    memcpy((char *)&packet + ((uintptr_t)&(field) - packet_offset), \
           &copy, sizeof(field)); } while (0)
#define GET_FLATPTR(x) (x)
#define SEGOFF_TO_FLATPTR(x) ((void *)(uintptr_t)(x).segoff)
#define warn_invalid(x) ((void)(x))
#define disk_ret(r, s) ((r)->status = (s))
static uintptr_t packet_offset;
static int legacy_buffer_fits(u16 offset, u32 size)
{
    return size <= 0x10000u - offset;
}
static unsigned senses;
static int sense_result;
static int cdrom_sense_status(struct drive_s *drive, u8 extdrive)
{
    (void)drive;
    assert(extdrive >= EXTSTART_CD);
    senses++;
    return sense_result;
}
static int send_disk_op(struct disk_op_s *op)
{
    calls++;
    assert(op->lba == expected_lba);
    if (op->command == CMD_VERIFY || op->command == CMD_SEEK)
        assert(op->buf_fl == NULL);
    op->count = backend_count;
    return backend_status;
}
""" + disk[start:end] + r"""
static u8 drive_number = 0x80, write_flag;
static void run(u16 si, u8 size, u8 reserved, u64 lba, u16 count,
                u32 data, int command, int want_status,
                u16 want_count, unsigned want_calls)
{
    struct bregs regs = { .si = si, .dl = drive_number, .al = write_flag,
                          .status = -1 };
    struct drive_s drive = { .sectors = capacity };
    expected_lba = lba;
    packet_offset = si;
    packet = (struct int13ext_s){ .size = size, .reserved = reserved,
        .count = count, .lba = lba, .data.segoff = data };
    reads = writes = calls = 0;
    extended_access(&regs, &drive, command);
    assert(regs.status == want_status && packet.count == want_count);
    assert(calls == want_calls);
    if (si > 0xfff0)
        assert(!reads && !writes);
    if (size < 16 || reserved)
        assert(!writes);
}

int main(void)
{
    backend_count = 2;
    run(0xfff0, 16, 0, 98, 2, 0x1000, CMD_READ, 0, 2, 1);
    run(0xfff1, 16, 0, 98, 2, 0x1000, CMD_READ, 1, 2, 0);
    run(0x100, 15, 0, 0, 2, 0x1000, CMD_READ, 1, 2, 0);
    run(0x100, 16, 1, 0, 2, 0x1000, CMD_READ, 1, 2, 0);
    run(0x100, 16, 0, 99, 2, 0x1000, CMD_READ, 1, 0, 0);
    run(0x100, 16, 0, UINT64_MAX, 2, 0x1000, CMD_READ, 1, 0, 0);
    run(0x100, 24, 0, 0, 2, UINT32_MAX, CMD_READ, 1, 0, 0);
    run(0x100, 24, 0, 0, 2, 0x1000, CMD_READ, 0, 2, 1);
    run(0x100, 16, 0, 0, 0, 0x1000, CMD_READ, 0, 0, 0);
    /* Last sector and crossing checks on decimal 500 GB and 1 TB. */
    capacity = 976562500ULL;
    run(0x100, 16, 0, capacity - 2, 2, 0x1000, CMD_READ, 0, 2, 1);
    run(0x100, 16, 0, capacity - 1, 2, 0x1000, CMD_READ, 1, 0, 0);
    capacity = 1953125000ULL;
    run(0x100, 16, 0, capacity - 2, 2, 0x1000, CMD_READ, 0, 2, 1);
    capacity = 5860000000ULL;
    run(0x100, 16, 0, 0xffffffffULL, 2, 0x1000, CMD_READ, 0, 2, 1);
    run(0x100, 16, 0, 0x100000000ULL, 2, 0x1000, CMD_READ, 0, 2, 1);
    run(0x100, 16, 0, capacity - 1, 2, 0x1000, CMD_READ, 1, 0, 0);
    /* A 2 TB disk and the basic EDD count-field boundary. */
    capacity = 3906250000ULL;
    backend_count = 127;
    run(0x100, 16, 0, capacity - 127, 127, 0x1000, CMD_READ, 0, 127, 1);
    run(0x100, 16, 0, 0, 128, 0x1000, CMD_READ, 1, 0, 0);
    run(0x100, 16, 0, 0, 255, 0x1000, CMD_READ, 1, 0, 0);
    run(0x100, 16, 0, 0, 0x0100, 0x1000, CMD_READ, 1, 0, 0);
    run(0x100, 16, 0, 0, 128, 0x1000, CMD_WRITE, 1, 0, 0);
    backend_count = 2;
    run(0x100, 16, 0, capacity - 2, 2, UINT32_MAX, CMD_VERIFY, 0, 2, 1);
    run(0x100, 16, 0, capacity - 1, 2, UINT32_MAX, CMD_VERIFY, 1, 0, 0);
    run(0x100, 16, 0, 0, 128, UINT32_MAX, CMD_VERIFY, 1, 0, 0);
    run(0x100, 16, 0, 0, 2, UINT32_MAX, CMD_WRITE, 1, 0, 0);
    run(0x100, 16, 0, 0, 2, UINT32_MAX, CMD_SEEK, 0, 2, 1);
    /* EDD 3.0 AH=43h: no verify is advertised by AH=48h.
     * Only AL=0 and 1 may reach the write backend; reject all others. */
    for (unsigned flag = 0; flag <= UINT8_MAX; flag++) {
        write_flag = flag;
        run(0x100, 16, 0, 10, 2, 0x1000, CMD_WRITE,
            flag > 1, flag > 1 ? 0 : 2, flag > 1 ? 0 : 1);
    }
    /* Verify flags belong only to the write function. */
    write_flag = 0xff;
    run(0x100, 16, 0, 10, 2, 0x1000, CMD_READ, 0, 2, 1);
    run(0x100, 16, 0, 10, 0, 0x1000, CMD_WRITE, 1, 0, 0);
    run(0xfff1, 16, 0, 10, 2, 0x1000, CMD_WRITE, 1, 2, 0);
    write_flag = 0;
    capacity = 100;
    backend_count = 1;
    backend_status = 0x20;
    run(0x100, 16, 0, 0, 2, 0x1000, CMD_READ, 0x20, 1, 1);
    assert(senses == 0);
    /* A failed CD transfer reports what the drive's sense data says. */
    drive_number = EXTSTART_CD;
    sense_result = DISK_RET_ECHANGED;
    run(0x100, 16, 0, 0, 2, 0x1000, CMD_READ, DISK_RET_ECHANGED, 1, 1);
    assert(senses == 1);
    sense_result = 0;
    run(0x100, 16, 0, 0, 2, 0x1000, CMD_READ, 0x20, 1, 1);
    assert(senses == 2);
    // A rejected write must not ask for or consume stale sense data.
    backend_status = DISK_RET_EWRITEPROTECT;
    backend_count = 0;
    sense_result = DISK_RET_ECHANGED;
    for (unsigned flag = 0; flag < 2; flag++) {
        write_flag = flag;
        run(0x100, 16, 0, 0, 2, 0x1000, CMD_WRITE, 3, 0, 1);
        assert(senses == 2);
    }
    backend_count = 1;
    /* Parameter errors are the caller's, so the drive is not asked. */
    run(0x100, 16, 0, 0, 128, 0x1000, CMD_READ, 1, 0, 0);
    backend_status = 0;
    run(0x100, 16, 0, 0, 2, 0x1000, CMD_READ, 0, 1, 1);
    assert(senses == 2);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-dap-") as tmp:
    work = Path(tmp)
    (work / "test.c").write_text(program)
    subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                    "-Wno-int-to-pointer-cast", "-Wno-address-of-packed-member",
                    str(work / "test.c"), "-o", str(work / "test")], check=True)
    subprocess.run([str(work / "test")], check=True)
print("SeaBIOS extended INT 13h packet checks passed")
