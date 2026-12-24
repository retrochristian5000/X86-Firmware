#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Probe the boot-122 BIOS status/EDD contract in an actual x86 guest."""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--bios", type=Path, required=True)
parser.add_argument("--qemu", default="qemu-system-i386")
args = parser.parse_args()
asm = r"""
bits 16
org 0x7c00
cli
xor ax, ax
mov ds, ax
mov es, ax
mov ss, ax
mov sp, 0x7000
sti
mov [drive], dl
; The boot-122 caller checks the returned drive and media bytes.
mov si, status
mov ax, 0x4b01
int 0x13
jc fail
cmp byte [status+1], 0
jne fail
mov al, [drive]
cmp [status+2], al
jne fail
; An unrelated floppy query must not invent a no-emulation CD.
mov byte [status+2], 0
mov si, status
xor dl, dl
mov ax, 0x4b01
int 0x13
jnc fail
cmp byte [status+2], 0xff
jne fail
; Terminating the optical status record must leave the drive accessible.
mov dl, [drive]
mov si, status
mov ax, 0x4b00
int 0x13
jc fail
cmp byte [status+1], 0
jne fail
mov al, [drive]
cmp [status+2], al
jne fail
mov dl, [drive]
mov si, status
mov ax, 0x4b01
int 0x13
jnc fail
cmp byte [status+2], 0xff
jne fail
; EDD reads remain legal on the physical 2048-byte optical device.
mov dl, [drive]
mov bx, 0x55aa
mov ah, 0x41
int 0x13
jc fail
cmp bx, 0xaa55
jne fail
test cx, 1
jz fail
mov dl, [drive]
mov si, dap
mov ah, 0x42
int 0x13
jc fail
cmp word [0x8000], 0x1234
jne fail
mov al, 0x10
jmp exit
fail:
mov al, 0x11
exit:
mov dx, 0xf4
out dx, al
cli
hlt
jmp $
drive db 0
status db 19
times 18 db 0
align 4, db 0
dap db 16, 0
dw 1, 0x8000, 0
dq 40
times 512-($-$$) db 0
"""
with tempfile.TemporaryDirectory(prefix="darwin-eltorito-") as tmp:
    work = Path(tmp)
    source = work / "boot.asm"
    source.write_text(asm)
    binary = work / "boot.bin"
    subprocess.run(["nasm", "-f", "bin", str(source), "-o", str(binary)], check=True)
    image = bytearray(48 * 2048)
    record = 17 * 2048
    image[record + 1:record + 1 + 29] = b"CD001\x01EL TORITO SPECIFICATION"
    struct.pack_into("<I", image, record + 0x47, 20)
    catalog = 20 * 2048
    image[catalog] = 1
    image[catalog + 30:catalog + 32] = b"\x55\xaa"
    checksum = sum(struct.unpack_from("<16H", image, catalog))
    struct.pack_into("<H", image, catalog + 28, (-checksum) & 0xffff)
    image[catalog + 32] = 0x88
    struct.pack_into("<H", image, catalog + 38, 1)
    struct.pack_into("<I", image, catalog + 40, 32)
    image[32 * 2048:32 * 2048 + 512] = binary.read_bytes()
    struct.pack_into("<H", image, 40 * 2048, 0x1234)
    iso = work / "boot.iso"
    iso.write_bytes(image)
    result = subprocess.run([args.qemu, "-M", "pc", "-bios", str(args.bios.resolve()),
                             "-m", "32", "-cdrom", str(iso), "-boot", "d",
                             "-display", "none", "-serial", "none", "-monitor", "none",
                             "-device", "isa-debug-exit,iobase=0xf4,iosize=4",
                             "-no-reboot"], capture_output=True, text=True, timeout=30)
    assert result.returncode == 33, (result.returncode, result.stdout, result.stderr)
print("Darwin-style no-emulation status and subsequent optical EDD read passed")
