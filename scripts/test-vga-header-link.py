#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the real SeaVGABIOS header jump through both ELF linkers."""

from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'vgasrc/vgaentry.S').read_text()
start = source.index('        .section .rom.header')
end = source.index('_rom_header_checksum:', start)
# Keep the production header instructions and place the target in another
# section at a nonzero displacement, rather than allowing assembly to
# resolve a same-section jump.
header = source[start:end].replace(
    ', _rom_header_checksum', '') + '''
        .space 32
        .section .text.entry,"ax",@progbits
        .global _optionrom_entry
_optionrom_entry:
        lretw
'''
layout = (ROOT / 'vgasrc/vgalayout.lds.S').read_text()
layout = '\n'.join(line.split('//', 1)[0] for line in layout.splitlines())

with tempfile.TemporaryDirectory(prefix='seabios-header-link-') as tmp:
    work = Path(tmp)
    (work / 'header.s').write_text(header)
    (work / 'layout.ld').write_text(layout)
    subprocess.run(['as', '--32', 'header.s', '-o', 'header.o'],
                   cwd=work, check=True)
    for linker in ('ld', 'ld.lld'):
        if not shutil.which(linker):
            raise SystemExit(f'{linker} required for header regression')
        subprocess.run([linker, '-m', 'elf_i386', '--fatal-warnings',
                        '--gc-sections', '-T', 'layout.ld', 'header.o',
                        '-o', 'header.elf'], cwd=work, check=True)
        subprocess.run(['objcopy', '-O', 'binary', 'header.elf', 'header.bin'],
                       cwd=work, check=True)
        rom = (work / 'header.bin').read_bytes()
        assert rom[:4] == bytes.fromhex('55aa00e9'), rom[:6].hex()
        displacement = int.from_bytes(rom[4:6], 'little', signed=True)
        assert displacement == 32, displacement
        assert rom[6 + displacement:] == b'\xcb', rom.hex()
        print(f'{linker}: ROM header near jump resolves to offset 0x26')
