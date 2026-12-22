#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual cold POST shadow trampoline with a synthetic ROM."""
import argparse
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", default="qemu-system-i386")
parser.add_argument("--assemble-only", action="store_true")
args = parser.parse_args()

# Link a deliberately large payload, not a padded small BIOS. The low
# C/D segments are initially unavailable through QEMU's ISA ROM alias.
prefix = r"""
.section .text
.code16
.org 0x14000
.long 0x12345678
.org 0x1fffc
.long 0x87654321
.org 0x30000
start:
    cli
    cld
    inb $0x92, %al
    orb $2, %al
    andb $0xfe, %al
    outb %al, $0x92
    lgdtl %cs:(gdt_desc - start)
    movl %cr0, %eax
    orl $1, %eax
    movl %eax, %cr0
    ljmpl $8, $pmode
gdt:
    .quad 0
    .quad 0x00cf9a000000ffff
    .quad 0x00cf92000000ffff
gdt_desc:
    .word 23
    .long gdt
.code32
pmode:
    movw $16, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movl $0x7000, %esp
    .set _early_shadow_start, 0xd4000
    .set _cfunc32flat_handle_post, verify
early_shadow_post:
"""
suffix = r"""
verify:
    cmpl $0x12345678, 0xd4000
    jne fail
    cmpl $0x87654321, 0xdfffc
    jne fail
    movb $0x10, %al
    jmp exit
fail:
    movb $0x20, %al
exit:
    outb %al, $0xf4
    cli
    hlt
.org 0x3fff0
.code16
    ljmpw $0xf000, $0
.org 0x40000
"""
with tempfile.TemporaryDirectory(prefix="seabios-early-shadow-") as tmp:
    p = Path(tmp)
    source = p / "probe.S"
    obj = p / "probe.o"
    rom = p / "probe.bin"
    source.write_text(prefix + (root / "src/early-shadow.S").read_text() + suffix)
    # Preprocess like the firmware build: early-shadow.S uses // comments.
    subprocess.run(["cc", "-m32", "-c", "-x", "assembler-with-cpp",
                    "-o", str(obj), str(source)], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0xc0000",
                    "--oformat", "binary", "-o", str(rom), str(obj)], check=True)
    assert rom.stat().st_size == 262144
    if not args.assemble_only:
        for machine in ("pc", "q35"):
            result = subprocess.run(
                [args.qemu, "-M", machine, "-accel", "tcg",
                 "-m", "32M", "-nodefaults", "-display", "none",
                 "-serial", "none", "-monitor", "none", "-no-reboot",
                 "-bios", str(rom), "-device", "isa-debug-exit,iobase=0xf4,iosize=4"],
                timeout=20)
            if result.returncode != 33:
                raise SystemExit(f"{machine}: early shadow failed: {result.returncode}")
            print(f"{machine}: 256 KiB early shadow passed")
