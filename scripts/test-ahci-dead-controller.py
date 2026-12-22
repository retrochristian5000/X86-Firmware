#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""INT 13h on an AHCI disk must return when the controller stops answering.

Boot q35 from an AHCI disk, then make the controller's cached register window
read all ones, as a PCI master abort does after an S3 wake or a removal: the
std-VGA framebuffer BAR is moved over the old ABAR and filled with 0xff, and
AHCI memory decode is switched off.  The BIOS must fail the read promptly."""

import argparse
from pathlib import Path
import subprocess
import tempfile
import time

PROBE = r"""
; q35 + AHCI boot disk + std VGA.  Make the cached ABAR window read all-ones
; (PCI master-abort behaviour) by moving the VGA framebuffer BAR over it, then
; call INT 13h.  The BIOS must return; the harness treats silence as a hang.
bits 16
org 0x7c00
    cli
    xor ax, ax
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov sp, 0x7000
    sti
    mov [drv], dl
    mov ax, 0x0202              ; stage 2 while the controller still works
    mov cx, 0x0002
    xor dh, dh
    mov bx, 0x7e00
    int 0x13
    jc fail
    jmp stage2
fail: mov al, 0xee
    out 0xf4, al
    hlt
drv db 0
    times 510-($-$$) db 0
    dw 0xaa55
stage2:
    ; ABAR of 00:1f.2 (BAR5, reg 0x24)
    mov ecx, 0x8000fa24
    call cfgrd
    and eax, 0xfffff000
    mov [abar], eax
    ; VGA 00:01.0: memory decode off, BAR0 = ABAR & 0xff000000, decode on
    mov ecx, 0x80000804
    call cfgrd
    and ax, 0xfffd
    call cfgwr
    mov ecx, 0x80000810
    mov eax, [abar]
    and eax, 0xff000000
    call cfgwr
    mov ecx, 0x80000804
    call cfgrd
    or ax, 2
    call cfgwr
    ; AHCI decode off: its window now reaches the framebuffer
    mov ecx, 0x8000fa04
    call cfgrd
    and ax, 0xfff9
    call cfgwr
    call unreal
    mov edi, [abar]
    mov ecx, 0x400
.f: mov dword [fs:edi], 0xffffffff
    add edi, 4
    loop .f
    mov si, m_rd
    call puts
    mov edi, [abar]
    mov eax, [fs:edi+0x110]     ; port 0 PxIS
    call hex32
    call nl
    mov si, m_go
    call puts
    mov ax, 0x0201
    mov cx, 0x0002
    xor dh, dh
    mov dl, [drv]
    xor bx, bx
    mov es, bx
    mov bx, 0x1000
    int 0x13
    pushf
    mov si, m_ret
    call puts
    mov al, ah
    call hex8
    pop ax
    and al, 1
    call hex8
    call nl
    mov al, 0x08
    out 0xf4, al
    hlt
cfgrd: mov eax, ecx
    mov dx, 0xcf8
    out dx, eax
    mov dx, 0xcfc
    in eax, dx
    ret
cfgwr: push eax
    mov eax, ecx
    mov dx, 0xcf8
    out dx, eax
    mov dx, 0xcfc
    pop eax
    out dx, eax
    ret
unreal: cli
    lgdt [gdtd]
    mov eax, cr0
    or al, 1
    mov cr0, eax
    jmp $+2
    mov bx, 8
    mov fs, bx
    and al, 0xfe
    mov cr0, eax
    jmp $+2
    xor bx, bx
    mov fs, bx
    sti
    ret
align 8
gdt: dq 0, 0x00cf92000000ffff
gdtd: dw 15
    dd gdt
puts: lodsb
    test al, al
    jz .r
    call putc
    jmp puts
.r: ret
putc: push dx
    mov dx, 0x402
    out dx, al
    pop dx
    ret
nl: mov al, 10
    jmp putc
hex32: push eax
    shr eax, 16
    call hex16
    pop eax
hex16: push ax
    mov al, ah
    call hex8
    pop ax
hex8: push ax
    shr al, 4
    call .n
    pop ax
    and al, 15
.n: add al, '0'
    cmp al, '9'
    jbe .o
    add al, 7
.o: jmp putc
abar dd 0
m_rd db 'ABAR PxIS reads ', 0
m_go db 'INT13-CALL', 10, 0
m_ret db 'INT13 returned AH/CF=', 0
    times 1536-($-$$) db 0
"""

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bios", required=True)
parser.add_argument("--qemu", default="qemu-system-i386")
parser.add_argument("--nasm", default="nasm")
parser.add_argument("--rom-path", action="append", default=[],
                    help="extra QEMU firmware directory (-L), e.g. for vgabios")
args = parser.parse_args()

with tempfile.TemporaryDirectory(prefix="seabios-ahci-dead-") as tmp:
    tmp = Path(tmp)
    (tmp / "probe.asm").write_text(PROBE)
    subprocess.run([args.nasm, "-f", "bin", "-o", str(tmp / "probe.bin"),
                    str(tmp / "probe.asm")], check=True)
    disk = tmp / "disk.raw"
    disk.write_bytes((tmp / "probe.bin").read_bytes().ljust(1 << 20, b"\0"))
    log = tmp / "debug.log"
    started = time.monotonic()
    try:
        result = subprocess.run(
            [args.qemu] + [a for d in args.rom_path for a in ("-L", d)] +
            ["-machine", "q35", "-accel", "tcg", "-m", "64",
             "-nodefaults", "-vga", "std", "-display", "none",
             "-serial", "none", "-parallel", "none", "-no-reboot",
             "-boot", "menu=off", "-bios", args.bios,
             "-chardev", f"file,id=dbg,path={log}",
             "-device", "isa-debugcon,iobase=0x402,chardev=dbg",
             "-device", "isa-debug-exit,iobase=0xf4,iosize=1",
             "-drive", f"file={disk},format=raw,if=none,id=hd",
             "-device", "ide-hd,drive=hd,bus=ide.0"],
            timeout=60)
        returncode = result.returncode
    except subprocess.TimeoutExpired:
        returncode = None
    elapsed = time.monotonic() - started
    text = log.read_text(errors="replace") if log.exists() else ""
    lines = [l for l in text.splitlines() if l.startswith(("ABAR", "INT13"))]
    print("\n".join(lines))
    if "ABAR PxIS reads FFFFFFFF" not in text:
        raise SystemExit("setup failed: the old ABAR window does not read all ones")
    if returncode is None:
        raise SystemExit("INT 13h did not return within 60 s (AHCI wait unbounded)")
    if returncode != 0x11 or "INT13 returned AH/CF=" not in text:
        raise SystemExit(f"unexpected exit {returncode}")
    status = text.split("INT13 returned AH/CF=")[1][:4]
    if status[2:] != "01" or status[:2] == "00":
        raise SystemExit(f"INT 13h reported success from a dead controller: {status}")
    if elapsed > 20:
        raise SystemExit(f"INT 13h took {elapsed:.0f} s to fail")
    print(f"AHCI dead controller: INT 13h failed with AH={status[:2]} after {elapsed:.1f} s")
