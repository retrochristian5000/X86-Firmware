#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the real disk boot and handoff functions with mocked BIOS I/O."""

from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/boot.c").read_text(encoding="utf-8")
start = source.index("static void\ncall_boot_entry(")
end = source.index("// Boot from a CD-ROM", start)
policy = (ROOT / "src/boot-signature.h").read_text(encoding="utf-8")
policy = policy[policy.index("static inline int\n"):policy.index("#endif")]

STUB = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
#define F_IF 0x0200
#define F_CF 0x0001
#define MBR_SIGNATURE 0xaa55
#define DISK_SECTOR_SIZE 512
#define dprintf(...) ((void)0)

struct segoff_s { u16 seg, offset; };
#define SEGOFF(s, o) ((struct segoff_s){ (s), (o) })
struct bregs {
    u16 flags, ax, es, ds, bx, cx, si;
    u8 dl, ah, al, cl;
    struct segoff_s code;
};
struct mbr_s { u8 data[510]; u16 signature; };
static struct mbr_s sector;
static u8 expected_drive;
static int CheckFloppySig;
static int reads, probes, edd_reads, measures, entries;
struct int13ext_s {
    u8 size, reserved;
    u16 count;
    struct segoff_s data;
    uint64_t lba;
} __attribute__((packed));
// The test host cannot address native stack objects via real-mode segments.
static struct int13ext_s *packet;
static struct segoff_s FLATPTR_TO_SEGOFF(void *p)
{
    assert((uintptr_t)p % 4 == 0);
    packet = p;
    return SEGOFF(0x800, 4);
}
enum read_mode { GOOD, UNSIGNED, ERROR, NO_HANDLER, NO_TRANSFER,
                 EDD_GOOD, EDD_BAD_MAGIC, EDD_NO_ACCESS, EDD_ERROR,
                 EDD_UNSIGNED, EDD_NO_TRANSFER, EDD_ZERO_COUNT };
static enum read_mode mode;

static u16 *mock_signature(u16 seg, size_t size)
{
    assert(seg == 0x07c0 && size == sizeof(u16));
    return &sector.signature;
}
#define GET_FARVAR(seg, var) (*mock_signature((seg), sizeof(var)))
#define SET_FARVAR(seg, var, val) (GET_FARVAR((seg), (var)) = (val))
static void *MAKE_FLATPTR(u16 seg, unsigned offset)
{
    assert(seg == 0x07c0 && offset == 0);
    return &sector;
}
static void memset_fl(void *ptr, u8 val, size_t size)
{
    assert(ptr == &sector && val == 0 && size == DISK_SECTOR_SIZE);
    memset(ptr, val, size);
}
static void call16_int(int nr, struct bregs *br)
{
    assert(nr == 0x13);
    assert(br->flags == (F_IF | F_CF));
    assert(br->dl == expected_drive);
    if (br->ah == 0x41) {
        assert((expected_drive & 0x80) && reads == 1 && probes++ == 0);
        assert(br->bx == 0x55aa);
        if (mode < EDD_GOOD)
            return;
        br->flags &= ~F_CF;
        br->bx = mode == EDD_BAD_MAGIC ? 0x55aa : 0xaa55;
        br->cx = mode == EDD_NO_ACCESS ? 2 : 1;
        br->dl ^= 1;
        return;
    }
    if (br->ah == 0x42) {
        assert(probes == 1 && edd_reads++ == 0);
        assert(br->ds == 0x800 && br->si == 4);
        assert(packet->size == 16 && packet->reserved == 0
               && packet->count == 1 && packet->lba == 0);
        assert(packet->data.seg == 0x07c0 && packet->data.offset == 0);
        for (size_t i = 0; i < sizeof(sector); i++)
            assert(((u8 *)&sector)[i] == 0);
        if (mode == EDD_ERROR) {
            sector.signature = MBR_SIGNATURE;
            return;
        }
        br->flags &= ~F_CF;
        if (mode == EDD_GOOD || mode == EDD_ZERO_COUNT)
            sector.signature = MBR_SIGNATURE;
        if (mode == EDD_ZERO_COUNT)
            packet->count = 0;
        br->dl ^= 1;
        return;
    }
    assert(reads++ == 0);
    assert(br->dl == expected_drive && br->es == 0x07c0);
    assert(br->ah == 2 && br->al == 1 && br->cl == 1);
    assert(sector.signature == 0);
    for (size_t i = 0; i < sizeof(sector.data); i++)
        assert(sector.data[i] == 0);
    if (mode == NO_HANDLER)
        return;
    if (mode == ERROR || mode >= EDD_GOOD) {
        memset(sector.data, 0x5a, sizeof(sector.data));
        sector.signature = MBR_SIGNATURE;
        return;
    }
    br->flags &= ~F_CF;
    /* An INT 13h hook can alter DL; handoff must use the original drive. */
    br->dl ^= 1;
    if (mode == GOOD)
        sector.signature = MBR_SIGNATURE;
}
static void tpm_add_bcv(u8 drive, void *buf, unsigned count)
{
    assert(reads == 1 && measures++ == 0 && entries == 0);
    assert(drive == expected_drive && buf == &sector && count == 512);
}
static void farcall16(struct bregs *br)
{
    assert(measures == 1 && entries++ == 0);
    assert(br->flags == F_IF && br->ax == MBR_SIGNATURE);
    assert(br->dl == expected_drive && br->ds == 0 && br->es == 0);
    assert(br->code.seg == 0 && br->code.offset == 0x7c00);
}
"""

CHECKS = r"""
static void run_case(enum read_mode read, u8 drive, int checksig, int success)
{
    mode = read;
    expected_drive = drive;
    reads = probes = edd_reads = measures = entries = 0;
    memset(&sector, 0xa5, sizeof(sector));
    sector.signature = MBR_SIGNATURE; // Stale data from previous boot.
    CheckFloppySig = checksig;
    boot_disk(drive);
    assert(reads == 1 && measures == success && entries == success);
    assert(probes == (!!(drive & 0x80)
                      && (read == ERROR || read == NO_HANDLER || read >= EDD_GOOD)));
    assert(edd_reads == (!!(drive & 0x80) && read >= EDD_GOOD
                         && read != EDD_BAD_MAGIC && read != EDD_NO_ACCESS));
}

int main(void)
{
    run_case(GOOD, 0x80, 1, 1);
    run_case(GOOD, 0x00, 1, 1);
    run_case(GOOD, 0x81, 1, 1);
    run_case(GOOD, 0x01, 1, 1);
    run_case(GOOD, 0x81, 0, 1);
    run_case(UNSIGNED, 0x80, 1, 0);
    run_case(ERROR, 0x80, 1, 0);
    run_case(NO_HANDLER, 0x00, 0, 0);
    run_case(NO_TRANSFER, 0x80, 1, 0);
    run_case(UNSIGNED, 0x00, 0, 1);
    run_case(UNSIGNED, 0x01, 0, 1);
    run_case(UNSIGNED, 0x01, 1, 0);
    run_case(UNSIGNED, 0x80, 0, 0);
    run_case(UNSIGNED, 0x81, 0, 0);
    run_case(NO_HANDLER, 0x81, 0, 0);
    run_case(NO_TRANSFER, 0x81, 0, 0);
    run_case(EDD_GOOD, 0x80, 1, 1);
    run_case(EDD_GOOD, 0x81, 0, 1);
    run_case(EDD_GOOD, 0x00, 0, 0);
    run_case(EDD_BAD_MAGIC, 0x80, 1, 0);
    run_case(EDD_NO_ACCESS, 0x80, 1, 0);
    run_case(EDD_ERROR, 0x80, 1, 0);
    run_case(EDD_UNSIGNED, 0x80, 0, 0);
    run_case(EDD_NO_TRANSFER, 0x80, 1, 0);
    run_case(EDD_ZERO_COUNT, 0x80, 1, 0);
    return 0;
}
"""

cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")

with tempfile.TemporaryDirectory(prefix="seabios-boot-handoff-") as temp:
    program = Path(temp) / "boot-handoff.c"
    binary = Path(temp) / "boot-handoff"
    program.write_text(STUB + policy + source[start:end] + CHECKS, encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

print("SeaBIOS disk boot handoff: 25 cases passed")
