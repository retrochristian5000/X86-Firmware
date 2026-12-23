#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check controller-wide rate selection across alternating floppy drives."""
from pathlib import Path
import argparse
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/hw/floppy.c").read_text()
body = source[source.index("static int\nfloppy_drive_pio("):
              source.index("/****************************************************************\n * Floppy media sense")]
body += source[source.index("static int\nfloppy_drive_readid("):
               source.index("// Only the 1.2MB")]
body += source[source.index("static int\nfloppy_dma_cmd("):
               source.index("/****************************************************************\n * Floppy handlers")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uintptr_t u32;
#define GET_GLOBALFLAT(x) (x)
#define GET_BDA(x) (bda.x)
#define SET_BDA(x,v) (bda.x=(v))
#define FLOPPY_MOTOR_TICKS 37
#define PORT_FD_CCR 0x3f7
#define FCF_WAITIRQ 0x100
#define FC_READ 0x7001
#define FC_WRITE 0x7002
#define FC_FORMAT 0x7003
#define FC_READID 0x7004
#define FC_CHECKIRQ 0
#define DISK_RET_SUCCESS 0
#define DISK_RET_EBOUNDARY 9
#define DISK_RET_EWRITEPROTECT 3
#define DISK_RET_ECONTROLLER 0x20
#define dprintf(...) ((void)0)
struct drive_s { u8 cntl_id; };
struct disk_op_s { struct drive_s *drive_fl; void *buf_fl; };
static struct {
    u8 floppy_motor_status, floppy_motor_counter;
    u8 floppy_media_state[2], floppy_return_status[7];
} bda;
static int ccr, expected, selected, writes, dma_starts, dma_finishes;
static int commands, select_error, pio_error, dma_error, reset_on_select;
static int floppy_drive_select(u8 drive)
{
    selected = drive;
    if (reset_on_select)
        ccr = 2;
    return select_error;
}
static void outb(int rate, int port)
{
    assert(selected >= 0 && port == PORT_FD_CCR);
    ccr = rate;
    writes++;
}
static int floppy_pio(int command, u8 *param)
{
    (void)command;
    assert(ccr == expected);
    commands++;
    for (int i = 0; i < 7; i++)
        param[i] = 0;
    return pio_error;
}
static int dma_floppy(u32 address, int count, int write)
{
    assert(address == 0x8000 && count > 0 && (write == 0 || write == 1));
    dma_starts++;
    return dma_error;
}
static void dma_floppy_finish(void) { dma_finishes++; }
"""
checks = r"""
int main(void)
{
    struct drive_s drive = {0};
    struct disk_op_s op = {&drive, (void*)0x8000};
    u8 param[8] = {0};
    int cmds[] = {FC_READ, FC_WRITE, FC_FORMAT};
    for (int a = 0; a < 4; a++)
      for (int b = 0; b < 4; b++)
        for (int reset = 0; reset < 2; reset++) {
          bda.floppy_media_state[0] = (a << 6) | 0x17;
          bda.floppy_media_state[1] = (b << 6) | 0x17;
          reset_on_select = reset;
          for (int c = 0; c < 3; c++)
            for (int d = 0; d < 2; d++) {
              drive.cntl_id = d;
              expected = d ? b : a;
              ccr = d ? a : b;
              selected = -1;
              assert(!floppy_dma_cmd(&op, 512, cmds[c], param));
              assert(ccr == expected && selected == d);
            }
        }
    assert(writes == 192 && commands == 192 && dma_finishes == 192);
    select_error = 0x20;
    assert(floppy_dma_cmd(&op, 512, FC_WRITE, param) == 0x20);
    assert(writes == 192 && commands == 192 && dma_finishes == 193);
    select_error = 0;
    pio_error = 0x20;
    assert(floppy_dma_cmd(&op, 512, FC_WRITE, param) == 0x20);
    assert(writes == 193 && commands == 193 && dma_finishes == 194);
    pio_error = 0;
    dma_error = 1;
    assert(floppy_dma_cmd(&op, 512, FC_READ, param) == 9);
    assert(writes == 193 && dma_finishes == 194);
    dma_error = 0;
    for (int rate = 0; rate < 4; rate++)
        for (int drive = 0; drive < 2; drive++) {
            expected = rate;
            ccr = (rate + 1) % 4;
            reset_on_select = 1;
            assert(!floppy_drive_readid(drive, rate, 0));
            assert(ccr == rate && selected == drive);
        }
    assert(writes == 201 && commands == 201);
    return 0;
}
"""

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", type=Path)
parser.add_argument("--bios", type=Path)
args = parser.parse_args()
if bool(args.qemu) != bool(args.bios):
    parser.error("provide --qemu and --bios together")
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
with tempfile.TemporaryDirectory(prefix="seabios-floppy-rate-") as tmp:
    root = Path(tmp)
    program = root / "rates.c"
    binary = root / "rates"
    program.write_text(stub + body + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
    print("192 mixed-drive read/write/format rates and 3 failure paths, plus 8 READ ID cases passed")

    if args.qemu:
        obj = root / "boot.o"
        a = root / "a.img"
        b = root / "b.img"
        subprocess.run(["as", "--32", "-o", str(obj),
                        str(Path(__file__).with_suffix(".S"))], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(a), str(obj)], check=True)
        assert a.stat().st_size == 512 and a.read_bytes()[-2:] == b"\x55\xaa"
        with a.open("r+b") as image:
            image.truncate(1440 * 1024)
        with b.open("wb") as image:
            image.truncate(720 * 1024)
        debug = root / "bios.log"
        for machine in ("pc,chipset-controllers=on", "pc-vs440fx"):
            try:
                result = subprocess.run([
                str(args.qemu.resolve()), "-M", machine, "-m", "32",
                "-accel", "tcg", "-nodefaults", "-vga", "none",
                "-display", "none", "-serial", "none", "-monitor", "none",
                "-no-reboot", "-bios", str(args.bios.resolve()), "-boot", "a",
                "-debugcon", f"file:{debug}", "-global", "isa-debugcon.iobase=0x402",
                "-drive", f"if=floppy,index=0,format=raw,snapshot=on,file={a}",
                "-drive", f"if=floppy,index=1,format=raw,snapshot=on,file={b}",
                "-device", "isa-debug-exit,iobase=0xf4,iosize=1",
                ], timeout=60)
            except subprocess.TimeoutExpired as exc:
                log = debug.read_text(errors="replace") if debug.exists() else ""
                raise SystemExit(f"{machine}: timed out: {log[-6000:]}") from exc
            if result.returncode != 33:
                raise SystemExit(f"{machine}: exit {result.returncode}: "
                                 f"{debug.read_text(errors='replace')[-6000:]}")
            print(f"{machine}: mixed 1.44/720 KiB floppy writes and readback passed")
