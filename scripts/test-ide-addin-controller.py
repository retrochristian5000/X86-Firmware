#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""An add-in native-mode PCI IDE controller must not clash with chipset IDE.

pc boots from a disk on the PIIX (compatibility mode, 1F0h/170h) with CD-ROMs
on a CMD646 (native mode).  The CMD646 must keep its own BARs: the boot disk
stays visible, the add-in CDs read correctly through INT 13h, and their
EDD DPTE names the native ports, not the PIIX's legacy ones."""

import argparse
from pathlib import Path
import subprocess
import tempfile

PROBE = r"""
bits 16
org 0x7c00
    cli
    xor ax, ax
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov sp, 0x7000
    sti
    mov byte [drv], 0xe0
.next:
    mov ah, 0x41                ; CD present?
    mov bx, 0x55aa
    mov dl, [drv]
    int 0x13
    jc .done
    mov dword [dap+8], 16       ; read LBA 16 (2048 bytes) to 2000:0000
    mov si, dap
    mov ah, 0x42
    mov dl, [drv]
    int 0x13
    mov al, 0x12
    jc .fail
    push ds
    mov ax, 0x2000
    mov ds, ax
    mov ax, [0]
    mov bx, [2046]
    pop ds
    mov cl, [drv]
    sub cl, 0xe0 - 0xa0         ; image for drive n is tagged A0h+n
    cmp al, cl
    mov al, 0x13
    jne .fail
    cmp ah, 16                  ; second byte holds the LBA
    jne .fail
    cmp bh, 16
    jne .fail
    mov word [edd], 30          ; DPTE must name the controller's own ports
    mov si, edd
    mov ah, 0x48
    mov dl, [drv]
    int 0x13
    mov al, 0x14
    jc .fail
    cmp word [edd], 30
    jb .fail
    les di, [edd+26]
    mov ax, [es:di]
    xor bx, bx
    mov es, bx
    cmp ax, 0x1f0
    mov al, 0x15
    je .fail
    cmp ax, 0x170
    je .fail
    inc byte [count]
    inc byte [drv]
    cmp byte [drv], 0xe4
    jb .next
.done:
    mov al, 0x10
    cmp byte [count], 3
    je .fail
    mov al, 0x16                ; not all three CDs were mapped
.fail:
    out 0xf4, al
    hlt
drv db 0
count db 0
dap db 16, 0
    dw 1, 0, 0x2000
    dd 0, 0
edd times 30 db 0
    times 510-($-$$) db 0
    dw 0xaa55
"""

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bios", required=True)
parser.add_argument("--qemu", default="qemu-system-i386")
parser.add_argument("--nasm", default="nasm")
parser.add_argument("--rom-path", action="append", default=[],
                    help="extra QEMU firmware directory (-L)")
args = parser.parse_args()

# Not every QEMU build has the CMD646 (Ubuntu's x86 QEMU lacks it).
devices = subprocess.run([args.qemu, "-device", "help"], capture_output=True,
                         text=True).stdout + ""
if '"cmd646-ide"' not in devices:
    print(f"SKIP: {args.qemu} has no cmd646-ide device"
          " (test-ide-legacy-bars.py covers the BAR placement)")
    raise SystemExit(0)

with tempfile.TemporaryDirectory(prefix="seabios-ide-addin-") as tmp:
    tmp = Path(tmp)
    (tmp / "probe.asm").write_text(PROBE)
    subprocess.run([args.nasm, "-f", "bin", "-o", str(tmp / "probe.bin"),
                    str(tmp / "probe.asm")], check=True)
    disk = tmp / "disk.raw"
    disk.write_bytes((tmp / "probe.bin").read_bytes().ljust(1 << 20, b"\0"))
    cmd = [args.qemu] + [a for d in args.rom_path for a in ("-L", d)] + [
        "-machine", "pc", "-accel", "tcg", "-m", "64", "-nodefaults",
        "-display", "none", "-serial", "none", "-parallel", "none",
        "-no-reboot", "-boot", "menu=off", "-bios", args.bios,
        "-device", "isa-debug-exit,iobase=0xf4,iosize=1",
        "-drive", f"file={disk},format=raw,if=none,id=hd",
        "-device", "ide-hd,drive=hd,bus=ide.0,unit=0,bootindex=0",
        "-device", "cmd646-ide,id=c"]
    for n, (bus, unit) in enumerate((("c.0", 1), ("c.1", 0), ("c.1", 1))):
        image = tmp / f"cd{n}.iso"
        image.write_bytes(b"".join(bytes([0xa0 + n, k]) * 1024 for k in range(32)))
        cmd += ["-drive", f"file={image},format=raw,if=none,id=cd{n},media=cdrom",
                "-device", f"ide-cd,drive=cd{n},bus={bus},unit={unit}"]
    try:
        result = subprocess.run(cmd, timeout=60, capture_output=True, text=True)
    except subprocess.TimeoutExpired:
        raise SystemExit("guest did not finish: the PIIX boot disk was probably hidden")
    code = result.returncode >> 1
    reasons = {0x12: "INT 13h CD read failed", 0x13: "CD data mismatch",
               0x14: "AH=48h failed", 0x15: "add-in CD DPTE names legacy ports",
               0x16: "not all three add-in CDs were mapped"}
    if result.returncode != 0x21:
        raise SystemExit(reasons.get(code, f"unexpected exit {result.returncode}"
                                     f" {result.stderr.strip()[:200]}"))
    print("IDE add-in controller: PIIX disk boots, CMD646 CDs read through native BARs")
