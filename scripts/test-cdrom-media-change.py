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
            disk.index("// IBM/MS set hardware configuration")]
config = disk[disk.index("// IBM/MS set hardware configuration"):
              disk.index("static void\ndisk_13XX(")]
eject = disk[disk.index("// IBM/MS eject media"):
             disk.index("// IBM/MS extended seek")]
capacity = disk[disk.index("// Report the capacity of the disc"):
                disk.index("// IBM/MS get drive parameters")]
assert "cdrom_edd_capacity(regs, drive_fl)" in disk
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
typedef uint64_t u64;
#define VARLOW
#define noinline
#define BUILD_MAX_EXTDRIVE 16
#define CDROM_DRIVERS 1
#define EXTSTART_HD 0x80
#define EXTSTART_CD 0xe0
#define CMD_REQUEST_SENSE 0x21
#define CMD_TEST_UNIT_READY 0x22
#define CMD_READ_CAPACITY 0x23
#define CMD_EJECT 0x24
#define DTYPE_ATA_ATAPI 5
#define DTYPE_AHCI_ATAPI 6
#define DTYPE_ATA 7
#define DISK_RET_ELOCKED 0xb1
#define DISK_RET_ENOTREMOVABLE 0xb2
#define DISK_RET_EINUSE 0xb3
#define DISK_RET_EEJECTFAILED 0xb5
#define F_CF 1
/* param_far points at offset 0; redirect each field into the test's edd. */
#define SET_FARVAR(seg, field, val) do { typeof(field) v_ = (val); \
    memcpy((char *)&edd + (uintptr_t)&(field), &v_, sizeof(v_)); } while (0)
#define GET_FLATPTR(x) (x)
#define be32_to_cpu(x) __builtin_bswap32(x)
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
struct drive_s { u16 blksize; u8 type; };
struct cdbres_read_capacity { u32 sectors; u32 blksize; } __attribute__((packed));
struct int13dpt_s { u16 size, infos; u32 cylinders, heads, spt; uint64_t sector_count; u16 blksize; } __attribute__((packed));
static struct int13dpt_s edd;
struct disk_op_s { struct drive_s *drive_fl; int command; u16 count; void *buf_fl; };
struct cdbres_request_sense {
    u8 errcode, segment, flags;
    u32 info;
    u8 additional;
    u32 specific;
    u8 asc, ascq;
    u32 reserved_0e;
} __attribute__((packed));
struct bregs { u8 dl, ah, al; int cf; uintptr_t si; u16 ds, flags; };
static u8 CDRom_locks[16];
static int veto, lock_during_hook;
static unsigned hooks;
static void call16_int(int vector, struct bregs *br)
{
    assert(vector == 0x15 && br->ah == 0x52 && br->dl >= 0xe0);
    hooks++;
    if (lock_during_hook)
        CDRom_locks[br->dl - EXTSTART_CD]++;
    br->ah = veto;
    br->flags = veto ? F_CF : 0;
}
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
static u8 pending_key, pending_asc, pending_ascq;
static u32 disc = 1000;
static unsigned capacity_reads, capacity_ua;
static unsigned ejects;
static int eject_unit_attention;
static u8 eject_key, eject_asc, eject_ascq;
static int eject_fail(u8 key, u8 asc, u8 ascq)
{
    pending_key = key;
    pending_asc = asc;
    pending_ascq = ascq;
    return DISK_RET_EBADTRACK;
}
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
        s->ascq = pending_ascq;
        pending_key = pending_asc = pending_ascq = 0;
        return 0;
    }
    if (op->command == CMD_READ_CAPACITY) {
        assert(op->count == 1);
        capacity_reads++;
        if (capacity_ua) {
            capacity_ua--;
            return eject_fail(0x06, 0x28, 0);
        }
        if (!disc)
            return eject_fail(0x02, 0x3a, 0);
        struct cdbres_read_capacity *c = op->buf_fl;
        c->sectors = __builtin_bswap32(disc - 1);
        c->blksize = __builtin_bswap32(2048);
        return 0;
    }
    if (op->command == CMD_EJECT) {
        assert(op->count == 0);
        ejects++;
        if (eject_unit_attention) {
            eject_unit_attention = 0;
            return eject_fail(0x06, 0x28, 0);
        }
        if (eject_key)
            return eject_fail(eject_key, eject_asc, eject_ascq);
        disc = 0;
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
    CDRom_changed[0] = CDRom_changed[1] = 0;

    // AH=48h: a readable disc reports its real capacity.
    struct drive_s cdd = { .blksize = 2048, .type = DTYPE_ATA_ATAPI };
    struct bregs regs = { .dl = 0xe0 };
    edd = (struct int13dpt_s){ .infos = 0x74, .sector_count = ~0ULL };
    regs.si = 0;
    cdrom_edd_capacity(&regs, &cdd);
    assert(edd.infos == 0x34 && edd.sector_count == 1000);

    // AH=48h immediately after a media swap must retry the capacity
    // command once after clearing unit attention, retaining AH=49h's latch.
    disc = 1734;
    capacity_ua = 1;
    edd = (struct int13dpt_s){ .infos = 0x74, .sector_count = ~0ULL };
    unsigned cap_before = capacity_reads;
    cdrom_edd_capacity(&regs, &cdd);
    assert(capacity_reads == cap_before + 2);
    assert(edd.infos == 0x34 && edd.sector_count == 1734);
    assert(ah49() == DISK_RET_ECHANGED);
    assert(ah49() == DISK_RET_SUCCESS);

    // Repeated unit attention must not cause an unbounded BIOS wait.
    capacity_ua = 3;
    cap_before = capacity_reads;
    edd = (struct int13dpt_s){ .infos = 0x74, .sector_count = ~0ULL };
    cdrom_edd_capacity(&regs, &cdd);
    assert(capacity_reads == cap_before + 2 && capacity_ua == 1);
    assert(edd.infos == 0x74 && edd.sector_count == ~0ULL);
    capacity_ua = 0;
    assert(ah49() == DISK_RET_ECHANGED);

    // Phoenix EDD AH=4Eh must not claim unsupported optical mode changes.
    // Legacy ATA packet transfers already use PIO; disabling DMA is safe.
    for (unsigned type = DTYPE_ATA_ATAPI; type <= DTYPE_AHCI_ATAPI; type++) {
        cdd.type = type;
        for (unsigned al = 0; al < 256; al++) {
            regs = (struct bregs){ .dl = 0xe0, .al = al };
            disk_134e(&regs, &cdd);
            if (type == DTYPE_ATA_ATAPI && al == 6)
                assert(!regs.cf && !regs.ah && !regs.al);
            else
                assert(regs.cf && regs.ah == DISK_RET_EPARAM);
        }
    }
    cdd.type = DTYPE_ATA_ATAPI;
    // Existing fixed disk behavior is outside this optical-drive change.
    for (unsigned al = 0; al < 256; al++) {
        regs = (struct bregs){ .dl = 0x80, .al = al };
        disk_134e(&regs, &cdd);
        assert(regs.cf == !(al == 1 || al == 3 || al == 4 || al == 6));
    }

    // AH=46h refuses while the BIOS lock count is held.
    CDRom_locks[0] = 1;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_ELOCKED && ejects == 0);
    CDRom_locks[0] = 0;

    // ... and when the drive itself holds the disc: real drives send
    // 53h/02h, QEMU sends 53h/00h with NOT READY.
    eject_key = 0x05; eject_asc = 0x53; eject_ascq = 0x02;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_ELOCKED && regs.cf);
    eject_key = 0x02; eject_ascq = 0x00;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_ELOCKED);
    // A mechanical failure is "eject failed", not "locked".
    eject_key = 0x04;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_EEJECTFAILED);
    eject_key = 0;

    // The OS may veto the eject through INT 15h AH=52h.
    veto = 0x86;
    unsigned before_ejects = ejects;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_ELOCKED && ejects == before_ejects);
    // A cache may veto removal because media is in use, not locked.
    veto = DISK_RET_EINUSE;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_EINUSE && regs.cf && ejects == before_ejects);
    veto = DISK_RET_ELOCKED;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_ELOCKED && regs.cf && ejects == before_ejects);
    veto = 0;

    // The hook can acquire a lock before returning success.
    lock_during_hook = 1;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_ELOCKED && regs.cf && ejects == before_ejects);
    assert(CDRom_locks[0] == 1);
    lock_during_hook = CDRom_locks[0] = 0;

    // AH=46h only accepts AL=0. Reserved values must not call the
    // operating system hook or touch the drive.
    unsigned before_hooks = hooks;
    for (unsigned al = 1; al < 256; al++) {
        regs = (struct bregs){ .dl = 0xe0, .al = al };
        disk_1346(&regs, &cdd);
        assert(regs.ah == DISK_RET_EPARAM && regs.cf);
        assert(hooks == before_hooks && ejects == before_ejects);
    }

    // A pending unit attention is cleared and the eject retried once.
    assert(ah49() == DISK_RET_SUCCESS);
    eject_unit_attention = 1;
    regs = (struct bregs){ .dl = 0xe0 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_SUCCESS && !regs.cf && disc == 0);
    // The eject is a media change.
    assert(ah49() == DISK_RET_ECHANGED);

    // With no disc AH=48h keeps the generic answer.
    edd = (struct int13dpt_s){ .infos = 0x74, .sector_count = ~0ULL };
    cdrom_edd_capacity(&regs, &cdd);
    assert(edd.infos == 0x74 && edd.sector_count == ~0ULL);

    // Not removable: hard disks cannot be ejected.
    regs = (struct bregs){ .dl = 0x80 };
    disk_1346(&regs, &cdd);
    assert(regs.ah == DISK_RET_ENOTREMOVABLE);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-cd-change-") as tmp:
    src = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    src.write_text(stub + sense_fn + ah49 + config + eject + capacity + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-o", str(exe), str(src)], check=True)
    subprocess.run([str(exe)], check=True)
print("CD media-change checks passed")
