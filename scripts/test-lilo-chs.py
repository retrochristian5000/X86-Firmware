#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the real CHS path used by LILO geometric and linear reads."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
disk = (root / "src/disk.c").read_text()
start = disk.index("static void noinline\nbasic_access(")
end = disk.index("// Perform read/write/verify using new-style", start)
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define noinline
#define GET_FLATPTR(x) (x)
#define MAKE_FLATPTR(seg, off) ((void *)(uintptr_t)(((u32)(seg) << 4) + (off)))
#define warn_invalid(r) ((void)(r))
#define DISK_RET_EPARAM 1
#define disk_ret(r, status) ((r)->result = (status))
struct chs_s { u16 cylinder, head, sector; };
struct drive_s { struct chs_s lchs; u64 sectors; };
struct bregs { u8 al, ch, cl, dh; u16 es, bx; int result; };
struct disk_op_s {
    struct drive_s *drive_fl;
    u16 command, count;
    u64 lba;
    void *buf_fl;
};
static unsigned calls;
static u64 expected_lba;
static u16 expected_count;
static struct chs_s getLCHS(struct drive_s *d) { return d->lchs; }
static int send_disk_op(struct disk_op_s *op)
{
    calls++;
    assert(op->lba == expected_lba && op->count == expected_count);
    assert(op->command == 2 && op->buf_fl == (void *)(uintptr_t)0x8000);
    return 0;
}
"""
checks = r"""
static void check(struct drive_s *d, unsigned c, unsigned h, unsigned s,
                  unsigned n, u64 lba, int ok)
{
    struct bregs r = {.al = n, .ch = c & 255,
        .cl = ((c >> 2) & 0xc0) | s, .dh = h, .es = 0x800, .result = -1};
    expected_lba = lba;
    expected_count = n;
    calls = 0;
    basic_access(&r, d, 2);
    assert(calls == (unsigned)ok);
    assert(r.result == !ok && r.al == (ok ? n : 0));
}
int main(void)
{
    struct drive_s d = {{1024, 16, 63}, 1024ULL * 16 * 63 - 2};
    check(&d, 0, 0, 1, 1, 0, 1);
    check(&d, 0, 0, 63, 2, 62, 1);
    check(&d, 255, 15, 63, 2, 256ULL * 16 * 63 - 1, 1);
    check(&d, 1023, 15, 60, 2, d.sectors - 2, 1);
    check(&d, 1023, 15, 61, 2, 0, 0);
    check(&d, 1023, 15, 62, 1, 0, 0);
    check(&d, 0, 0, 0, 1, 0, 0);
    check(&d, 0, 16, 1, 1, 0, 0);
    d.sectors = UINT64_MAX;
    check(&d, 1023, 15, 63, 1, 1024ULL * 16 * 63 - 1, 1);
    check(&d, 1023, 15, 63, 2, 0, 0);
    d.lchs.cylinder = 1025;
    check(&d, 0, 0, 1, 1, 0, 0);
    d.lchs = (struct chs_s){1024, 257, 63};
    check(&d, 0, 0, 1, 1, 0, 0);
    d.lchs = (struct chs_s){1024, 16, 64};
    check(&d, 0, 0, 1, 1, 0, 0);
    d.lchs = (struct chs_s){1, 1, 1};
    d.sectors = 0;
    check(&d, 0, 0, 1, 1, 0, 0);
    d.sectors = 1;
    check(&d, 0, 0, 1, 1, 0, 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-lilo-chs-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + disk[start:end] + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("LILO-style CHS reads: 15 cases passed")
