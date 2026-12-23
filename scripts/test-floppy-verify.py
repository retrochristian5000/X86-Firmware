#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise INT 13h verify against readable and failing FAT12 sectors."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/hw/floppy.c").read_text()
body = src[src.index("static int\nfloppy_verify("):
           src.index("// format diskette track")]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint64_t u64;
#define GET_GLOBAL(x) (x)
#define GET_GLOBALFLAT(x) (x)
#define FLOPPY_VERIFY_BYTES 2048
#define DISK_SECTOR_SIZE 512
#define DISK_RET_SUCCESS 0
#define DISK_RET_ECONTROLLER 0x20
#define CMD_READ 2
#define CMD_VERIFY 4
struct chs_s { u16 sector; };
struct drive_s { struct chs_s lchs; };
struct disk_op_s {
    void *buf_fl;
    struct drive_s *drive_fl;
    u8 command;
    u16 count;
    u64 lba;
};
static unsigned char scratch[2048] __attribute__((aligned(2048)));
static void *FloppyVerifyBuf = scratch;
static u64 cursor, failure;
static unsigned total, calls;
static struct chs_s lba2chs(struct disk_op_s *op)
{
    return (struct chs_s){op->lba % op->drive_fl->lchs.sector + 1};
}
static int floppy_read(struct disk_op_s *op)
{
    unsigned spt = op->drive_fl->lchs.sector;
    assert(op->command == CMD_READ && op->buf_fl == scratch);
    assert(op->lba == cursor && op->count && op->count <= 4);
    assert(op->count <= spt - cursor % spt);
    calls++;
    if (failure >= cursor && failure < cursor + op->count)
        return 0x20;
    cursor += op->count;
    total += op->count;
    return 0;
}
"""
checks = r"""
int main(void)
{
    unsigned cases = 0;
    u16 geometries[] = {8,9,15,18,36};
    struct drive_s drive;
    for (unsigned i = 0; i < sizeof(geometries)/sizeof(*geometries); i++) {
        drive.lchs.sector = geometries[i];
        for (u64 start = 0; start < geometries[i]; start++) {
            for (u16 count = 1; count <= 128; count++) {
                struct disk_op_s op = {(void*)0x8000, &drive, CMD_VERIFY,
                                       count, start};
                failure = UINT64_MAX;
                cursor = start; total = 0;
                assert(!floppy_verify(&op));
                assert(op.count == count && total == count);
                assert(op.lba == start && op.buf_fl == (void*)0x8000
                       && op.command == CMD_VERIFY);
                cases++;
                for (u16 offset = 0; offset < count; offset++) {
                    cursor = start; total = 0; op.count = count;
                    failure = start + offset;
                    assert(floppy_verify(&op) == 0x20);
                    assert(op.count == total && total <= offset
                           && offset - total < 4);
                    assert(op.lba == start && op.buf_fl == (void*)0x8000);
                    cases++;
                }
            }
        }
    }
    struct disk_op_s op = {(void*)0x8000, &drive, CMD_VERIFY, 1, 0};
    FloppyVerifyBuf = NULL;
    unsigned before = calls;
    assert(floppy_verify(&op) == 0x20 && !op.count && calls == before);
    assert(cases == 721024);
    return 0;
}
"""

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", type=Path)
parser.add_argument("--bios", type=Path)
args = parser.parse_args()
if bool(args.qemu) != bool(args.bios):
    parser.error("provide --qemu and --bios together")
cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
with tempfile.TemporaryDirectory(prefix="floppy-verify-") as tmp:
    work = Path(tmp)
    program = work / "verify.c"
    executable = work / "verify"
    program.write_text(stub + body + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
    print("721024 floppy verify success and partial-error checks passed")
    for error in (0, 1):
        obj = work / "boot.o"
        disk = work / "disk.img"
        subprocess.run(["as", "--32", f"--defsym=EXPECT_ERROR={error}",
                        "-o", str(obj), str(Path(__file__).with_suffix(".S"))],
                       check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(disk), str(obj)], check=True)
        assert disk.stat().st_size == 512 and disk.read_bytes()[-2:] == b"\x55\xaa"
        with disk.open("r+b") as f:
            f.truncate(1440 * 1024)
            for lba in (1, 10):
                f.seek(lba * 512)
                f.write(b"\xf0\xff\xff")
        if not args.qemu:
            continue
        if error:
            cfg = work / "error.conf"
            cfg.write_text('[inject-error]\nevent = "read_aio"\n'
                           'errno = "5"\nsector = "5"\n')
            path = f"blkdebug:{cfg}:{disk}"
        else:
            path = str(disk)
        log = work / "bios.log"
        cmd = [str(args.qemu.resolve()), "-M", "pc-vs440fx", "-m", "32",
               "-accel", "tcg", "-nodefaults", "-vga", "none", "-display", "none",
               "-serial", "none", "-monitor", "none", "-no-reboot",
               "-bios", str(args.bios.resolve()), "-boot", "a",
               "-drive", f"if=floppy,format=raw,readonly=on,file={path}",
               "-debugcon", f"file:{log}", "-global", "isa-debugcon.iobase=0x402",
               "-device", "isa-debug-exit,iobase=0xf4,iosize=1"]
        result = subprocess.run(cmd, timeout=60)
        if result.returncode != 33:
            raise SystemExit(f"FAT12 verify error={error} exit={result.returncode}: "
                             f"{log.read_text(errors='replace')[-5000:]}")
        print(f"FAT12 verify error={error}: BIOS status, count and buffer passed")
