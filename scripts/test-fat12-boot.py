#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Boot disposable FAT12 volumes through BIOS, not a proprietary DOS image."""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile

SOURCE = r"""
.code16
.global _start
_start:
    jmp entry
    nop
    .ascii "WHPFAT12"
bps: .word 512
spc: .byte SPC
    .word 1
    .byte 2
    .word 224
    .word SECTORS
media: .byte MEDIA_ID
fat_size: .word FAT_SECTORS
spt: .word SPT
heads: .word 2
    .long 0, 0
    .byte 0, 0, 0x29
    .long 0x12345678
    .ascii "WHP TEST   FAT12   "
entry:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %ss
    movw $0x7c00, %sp
    sti
    movb %dl, drive
    /* DOS can copy the BIOS DPT at ES:DI to calculate track geometry. */
    movw $0x0800, %ax
    int $0x13
    jc fail
    cmpb $TYPE, %bl
    jne fail
    cmpb $SPT, %cl
    jne fail
    cmpb $79, %ch
    jne fail
    cmpb $1, %dh
    jne fail
    cmpb $SPT, %es:4(%di)
    jne fail
    cmpb $2, %es:3(%di)
    jne fail
    cmpb $FORMAT_GAP, %es:7(%di)
    jne fail
    cmpb $TYPE, %es:13(%di)
    jne fail
    xorw %ax, %ax
    movw %ax, %es
    /* FAT12 entry 2 -> 5 and entry 5 -> EOC. */
    movw $1, %ax
    call read_lba
    movb media, %al
    cmpb %al, 0x8000
    jne fail
    cmpw $0xffff, 0x8001
    jne fail
    movw 0x8003, %ax
    andw $0x0fff, %ax
    cmpw $5, %ax
    jne fail
    movw 0x8007, %ax
    shrw $4, %ax
    cmpw $0x0fff, %ax
    jne fail
    /* The root directory follows both FAT copies. */
    movw fat_size, %ax
    shlw $1, %ax
    incw %ax
    movw %ax, root_lba
    call read_lba
    cmpw $0x5250, 0x8000
    jne fail
    cmpw $0x424f, 0x8002
    jne fail
    cmpw $2, 0x801a
    jne fail
    /* Cluster 2, then fragmented cluster 5. */
    movw root_lba, %ax
    addw $14, %ax
    movw %ax, data_lba
    call read_lba
    cmpw $0x1234, 0x8000
    jne fail
    xorw %ax, %ax
    movb spc, %al
    movw %ax, %bx
    shlw $1, %ax
    addw %bx, %ax
    addw data_lba, %ax
    call read_lba
    cmpw $0x5678, 0x8000
    jne fail
    movb $0x10, %al
    jmp finish
/* Convert LBA using the filesystem BPB, then read a 512-byte sector. */
read_lba:
    xorw %dx, %dx
    divw spt
    incw %dx
    movb %dl, %cl
    xorw %dx, %dx
    divw heads
    movb %al, %ch
    movb %dl, %dh
    movb drive, %dl
    movw $0x8000, %bx
    movw $0x0201, %ax
    int $0x13
    jc fail
    cmpb $1, %al
    jne fail
    ret
fail:
    movb $0x11, %al
finish:
    outb %al, $0xf4
    cli
    hlt
drive: .byte 0
root_lba: .word 0
data_lba: .word 0
.org 510
.word 0xaa55
"""


def image(root, spt, spc, fat_count, media_id, drive_type, gap):
    total = 160 * spt
    definitions = {'SPT': spt, 'SPC': spc, 'FAT_SECTORS': fat_count,
                   'SECTORS': total, 'MEDIA_ID': media_id,
                   'TYPE': drive_type, 'FORMAT_GAP': gap}
    asm, obj, boot = (root / n for n in ('boot.S', 'boot.o', 'boot.bin'))
    asm.write_text(SOURCE)
    args = [arg for k, v in definitions.items()
            for arg in ('--defsym', f'{k}={v}')]
    subprocess.run(['as', '--32', '--fatal-warnings', *args,
                    str(asm), '-o', str(obj)], check=True)
    subprocess.run(['ld', '-m', 'elf_i386', '-Ttext', '0x7c00',
                    '--oformat', 'binary', str(obj), '-o', str(boot)], check=True)
    disk = bytearray(total * 512)
    sector = boot.read_bytes()
    assert len(sector) == 512 and sector[-2:] == b'\x55\xaa'
    disk[:512] = sector
    fat = bytearray(fat_count * 512)
    fat[:3] = bytes((media_id, 0xff, 0xff))
    # Packed 12-bit values: cluster 2 points to 5, cluster 5 terminates.
    fat[3:5] = b'\x05\x00'
    fat[7:9] = b'\xf0\xff'
    for copy in (0, 1):
        off = (1 + copy * fat_count) * 512
        disk[off:off + len(fat)] = fat
    root_sector = 1 + 2 * fat_count
    off = root_sector * 512
    disk[off:off + 11] = b'PROBE   BIN'
    disk[off + 11] = 0x20
    struct.pack_into('<HI', disk, off + 26, 2, spc * 1024)
    data = root_sector + 14
    struct.pack_into('<H', disk, data * 512, 0x1234)
    struct.pack_into('<H', disk, (data + 3 * spc) * 512, 0x5678)
    assert (total - data) // spc < 4085  # FAT12 cluster count
    return disk


def optical(disk, media):
    block, boot_lba = 2048, 24
    blocks = boot_lba + len(disk) // block
    iso = bytearray(blocks * block)
    pvd = 16 * block
    iso[pvd:pvd + 7] = b'\x01CD001\x01'
    struct.pack_into('<I', iso, pvd + 80, blocks)
    struct.pack_into('>I', iso, pvd + 84, blocks)
    struct.pack_into('<H', iso, pvd + 128, block)
    struct.pack_into('>H', iso, pvd + 130, block)
    record = 17 * block
    iso[record:record + 7] = b'\x00CD001\x01'
    iso[record + 7:record + 30] = b'EL TORITO SPECIFICATION'
    struct.pack_into('<I', iso, record + 71, 20)
    iso[18 * block:18 * block + 7] = b'\xffCD001\x01'
    catalog = 20 * block
    iso[catalog] = 1
    iso[catalog + 30:catalog + 32] = b'\x55\xaa'
    struct.pack_into('<H', iso, catalog + 28,
                     -sum(struct.unpack_from('<16H', iso, catalog)) & 0xffff)
    iso[catalog + 32:catalog + 34] = bytes((0x88, media))
    struct.pack_into('<H', iso, catalog + 38, 1)
    struct.pack_into('<I', iso, catalog + 40, boot_lba)
    iso[boot_lba * block:] = disk
    return iso


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--qemu', type=Path)
    parser.add_argument('--bios', type=Path)
    args = parser.parse_args()
    if args.qemu and not args.bios:
        parser.error('--bios is required with --qemu')
    with tempfile.TemporaryDirectory(prefix='fat12-boot-') as tmp:
        root = Path(tmp)
        for media, options in enumerate(((15, 1, 7, 0xf9, 2, 0x54),
                                         (18, 1, 9, 0xf0, 4, 0x6c),
                                         (36, 2, 9, 0xf0, 5, 0x53)), 1):
            disk = image(root, *options)
            print(f'FAT12 {len(disk) // 1024} KiB assembled', flush=True)
            iso = root / 'boot.iso'
            iso.write_bytes(optical(disk, media))
            if not args.qemu:
                continue
            if media == 2:
                floppy = root / 'floppy.img'
                floppy.write_bytes(disk)
                result = subprocess.run([
                    str(args.qemu.resolve()), '-M', 'pc,chipset-controllers=on',
                    '-accel', 'tcg', '-m', '32', '-nodefaults', '-display', 'none',
                    '-serial', 'none', '-monitor', 'none', '-no-reboot',
                    '-bios', str(args.bios.resolve()), '-boot', 'a',
                    '-drive', f'if=floppy,format=raw,readonly=on,file={floppy}',
                    '-device', 'isa-debug-exit,iobase=0xf4,iosize=1',
                ], capture_output=True, timeout=30)
                if result.returncode != 33:
                    raise RuntimeError(f'FAT12 physical floppy: {result.returncode}: '
                                       f'{result.stderr!r}')
                print('Physical 1.44 MiB FAT12 floppy BIOS reads passed')
            for profile in ('ide-cd', 'toshiba-xm-6202b'):
                result = subprocess.run([
                    str(args.qemu.resolve()), '-M', 'pc-vs440fx,accel=tcg',
                    '-m', '32', '-nodefaults', '-display', 'none',
                    '-serial', 'none', '-monitor', 'none', '-no-reboot',
                    '-bios', str(args.bios.resolve()), '-boot', 'd',
                    '-drive', f'if=none,format=raw,media=cdrom,readonly=on,id=cd,file={iso}',
                    '-device', f'{profile},drive=cd,bus=ide.1,unit=0',
                    '-device', 'isa-debug-exit,iobase=0xf4,iosize=1',
                ], capture_output=True, timeout=30)
                if result.returncode != 33:
                    raise RuntimeError(f'{profile} {media}: {result.returncode}: '
                                       f'{result.stderr!r}')
                print(f'{profile}: FAT12 {len(disk) // 1024} KiB BIOS reads passed')


if __name__ == '__main__':
    main()
