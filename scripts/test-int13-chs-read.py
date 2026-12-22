#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual legacy CHS request bounds with mocked disk dispatch."""
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/disk.c").read_text()
body = src[src.index("static void noinline\nbasic_access"):
           src.index("// Perform read/write/verify using new-style")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define noinline
#define DISK_RET_EPARAM 1
#define CMD_READ 2
#define GET_FLATPTR(x) (x)
#define MAKE_FLATPTR(s, o) ((void *)(uintptr_t)(((u32)(s)<<4)+(o)))
struct chs_s { u16 cylinder, head, sector; };
struct drive_s { struct chs_s lchs; u64 sectors; };
struct disk_op_s {
    struct drive_s *drive_fl;
    u16 command, count;
    u64 lba;
    void *buf_fl;
};
struct bregs { u8 al, ah, ch, cl, dh; u16 es, bx; int cf; };
static unsigned calls;
static u64 expected_lba;
static unsigned expected_count;
static int partial;
static struct chs_s getLCHS(struct drive_s *d) { return d->lchs; }
static void warn_invalid(struct bregs *r) { (void)r; }
static void disk_ret(struct bregs *r, int status)
{
    r->ah = status; r->cf = !!status;
}
static int send_disk_op(struct disk_op_s *op)
{
    calls++;
    assert(op->command == CMD_READ && op->lba == expected_lba);
    assert(op->count == expected_count && (uintptr_t)op->buf_fl == 0x7c00);
    if (partial) {
        op->count = 1;
        return 0x20;
    }
    return 0;
}
"""
checks = r"""
static void check(struct drive_s *d, unsigned c, unsigned h, unsigned s,
                  unsigned n, int valid)
{
    struct bregs r = {.al=n, .ch=c, .cl=s|((c>>2)&0xc0), .dh=h, .bx=0x7c00};
    unsigned before = calls;
    expected_lba = ((u64)c*d->lchs.head+h)*d->lchs.sector+s-1;
    expected_count = n;
    basic_access(&r, d, CMD_READ);
    assert(calls == before + valid);
    assert(r.cf == (!valid || partial));
    assert(r.ah == (!valid ? 1 : partial ? 0x20 : 0));
    assert(r.al == (!valid ? 0 : partial ? 1 : n));
}
int main(void)
{
    struct drive_s f = {{80,2,18}, 2880}, h = {{1024,256,63}, 16515072};
    check(&f,0,0,1,1,1);
    check(&f,0,0,18,2,1);
    check(&f,79,1,18,1,1);
    check(&f,79,1,18,2,0);
    check(&f,79,1,1,19,0);
    check(&f,80,0,1,1,0);
    check(&f,0,2,1,1,0);
    check(&f,0,0,0,1,0);
    check(&f,0,0,19,1,0);
    check(&f,0,0,1,0,0);
    check(&f,0,0,1,129,0);
    check(&h,1023,255,63,1,1);
    check(&h,1023,255,63,2,0);
    check(&h,0,0,1,128,1);
    // A disk may be shorter than its advertised CHS geometry.
    f.sectors = 2879;
    check(&f,79,1,17,1,1);
    check(&f,79,1,17,2,0);
    check(&f,79,1,18,1,0);
    partial=1;
    check(&f,0,0,1,2,1);
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-int13-chs-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + body + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("INT 13h CHS read: 18 boundary and status checks passed")
