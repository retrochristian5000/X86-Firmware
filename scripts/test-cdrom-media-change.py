#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test CD media-change reporting through INT 13h AH=42h and AH=49h."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
disk = (root / "src/disk.c").read_text()
sense_fn = disk[disk.index("// Media changes seen on each CD drive"):
                disk.index("// Perform read/write/verify using old-style")]
ah49 = disk[disk.index("static void\ndisk_1349("):
            disk.index("static void\ndisk_134e01(")]
access = disk[disk.index("extended_access(struct bregs"):
              disk.index("Hard Drive functions")]
# The read path must consult the sense data for CD failures only.
assert "regs->dl >= EXTSTART_CD" in access
assert "cdrom_sense_status(drive_fl, regs->dl)" in access
assert access.index("send_disk_op(&dop)") < access.index("cdrom_sense_status(")

stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define VARLOW
#define noinline
#define BUILD_MAX_EXTDRIVE 16
#define CDROM_DRIVERS 1
#define EXTSTART_HD 0x80
#define EXTSTART_CD 0xe0
#define CMD_REQUEST_SENSE 0x21
#define CMD_TEST_UNIT_READY 0x22
#define DISK_RET_SUCCESS 0x00
#define DISK_RET_EPARAM 0x01
#define DISK_RET_ECHANGED 0x06
#define DISK_RET_EBADTRACK 0x0c
#define DISK_RET_ENOMEDIA 0x31
#define DISK_RET_ENOTREADY 0xaa
#define GET_LOW(v) (v)
#define SET_LOW(v, x) ((v) = (x))
#define GET_SEG(s) 0
#define MAKE_FLATPTR(seg, p) ((void *)(p))
struct drive_s { int unused; };
struct disk_op_s { struct drive_s *drive_fl; int command; u16 count; void *buf_fl; };
struct cdbres_request_sense {
    u8 errcode, segment, flags;
    u32 info;
    u8 additional;
    u32 specific;
    u8 asc, ascq;
    u32 reserved_0e;
} __attribute__((packed));
struct bregs { u8 dl, ah; int cf; };
static void disk_ret(struct bregs *regs, u8 code)
{
    regs->ah = code;
    regs->cf = code != 0;
}

// Scripted drive: each queued condition fails one command, then is read
// by REQUEST SENSE; an empty queue means ready.
struct cond { u8 key, asc; };
static struct cond queue[8];
static unsigned head, tail, turs, senses;
static int sense_fails;
static u8 pending_key, pending_asc;
static int send_disk_op(struct disk_op_s *op)
{
    if (op->command == CMD_REQUEST_SENSE) {
        senses++;
        if (sense_fails)
            return DISK_RET_EBADTRACK;
        struct cdbres_request_sense *s = op->buf_fl;
        assert(op->count == 1);
        s->flags = pending_key;
        s->asc = pending_asc;
        pending_key = pending_asc = 0;
        return 0;
    }
    assert(op->command == CMD_TEST_UNIT_READY && op->count == 0);
    turs++;
    if (head == tail)
        return 0;
    pending_key = queue[head].key;
    pending_asc = queue[head].asc;
    head++;
    return DISK_RET_EBADTRACK;
}
static void push(u8 key, u8 asc)
{
    queue[tail++] = (struct cond){ key, asc };
}
"""
checks = r"""
static struct drive_s cd;
static u8 ah49(void)
{
    struct bregs regs = { .dl = 0xe0 };
    disk_1349(&regs, &cd);
    assert(regs.cf == (regs.ah != 0));
    return regs.ah;
}
int main(void)
{
    // A ready drive with an unchanged disc.
    assert(ah49() == DISK_RET_SUCCESS);

    // Unit attention after a swap is reported once.
    push(0x06, 0x28);
    assert(ah49() == DISK_RET_ECHANGED);
    assert(ah49() == DISK_RET_SUCCESS);

    // QEMU reports a swap as "no medium", then unit attention.
    push(0x02, 0x3a);
    push(0x06, 0x28);
    assert(ah49() == DISK_RET_ECHANGED);
    assert(ah49() == DISK_RET_ECHANGED);
    assert(ah49() == DISK_RET_SUCCESS);

    // A read that failed with unit attention: the read sees "changed" and
    // AH=49h still reports the change once, without asking the drive.
    pending_key = 0x06;
    pending_asc = 0x28;
    assert(cdrom_sense_status(&cd, 0xe0) == DISK_RET_ECHANGED);
    unsigned before = turs;
    assert(ah49() == DISK_RET_ECHANGED);
    assert(turs == before);
    assert(ah49() == DISK_RET_SUCCESS);

    // No medium is reported as such and counts as a change.
    pending_key = 0x02;
    pending_asc = 0x3a;
    assert(cdrom_sense_status(&cd, 0xe0) == DISK_RET_ENOMEDIA);
    assert(ah49() == DISK_RET_ECHANGED);

    // Becoming ready is "not ready", not a change.
    pending_key = 0x02;
    pending_asc = 0x04;
    assert(cdrom_sense_status(&cd, 0xe0) == DISK_RET_ENOTREADY);
    assert(ah49() == DISK_RET_SUCCESS);

    // Other errors keep the transport's own status.
    pending_key = 0x03;
    pending_asc = 0x11;
    assert(cdrom_sense_status(&cd, 0xe0) == 0);

    // If REQUEST SENSE itself fails, nothing is invented.
    sense_fails = 1;
    assert(cdrom_sense_status(&cd, 0xe0) == 0);
    push(0x06, 0x28);
    assert(ah49() == DISK_RET_SUCCESS);
    sense_fails = 0;

    // Changes are tracked per drive.
    pending_key = 0x06;
    assert(cdrom_sense_status(&cd, 0xe1) == DISK_RET_ECHANGED);
    head = tail = 0;
    assert(ah49() == DISK_RET_SUCCESS);
    assert(CDRom_changed[1] == 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-cd-change-") as tmp:
    src = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    src.write_text(stub + sense_fn + ah49 + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-o", str(exe), str(src)], check=True)
    subprocess.run([str(exe)], check=True)
print("CD media-change checks passed")
