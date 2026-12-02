#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the linked PCIR data and reject malformed option ROM images."""

from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'vgasrc/vgainit.c').read_text()
start = source.index('struct pci_data rom_pci_data ')
end = source.index('\n};', start) + len('\n};')
decl = source[start:end]
types = (ROOT / 'src/std/optionrom.h').read_text()
start = types.index('struct pci_data {')
end = types.index('} PACKED;', start) + len('} PACKED;')
stub = r"""
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define PACKED __attribute__((packed))
#define VAR16 __attribute__((section(".data16.pcir")))
#define VISIBLE16 __attribute__((used))
#define __aligned(x) __attribute__((aligned(x)))
#define PCI_ROM_SIGNATURE 0x52494350
#define CONFIG_VGA_VID 0x1013
#define CONFIG_VGA_DID 0x00b8
#define PCIROM_CODETYPE_X86 0
"""
# Deliberately put an odd number of bytes ahead of PCIR.
header = r"""
.section .rom.header,"ax",@progbits
.code16
.word 0xaa55
.byte 0
jmp _optionrom_entry
.byte 0
.space 17
.word rom_pci_data
.word 0
.byte 0
.section .text.entry,"ax",@progbits
.global _optionrom_entry
_optionrom_entry:
lretw
.byte 0
"""
layout = (ROOT / 'vgasrc/vgalayout.lds.S').read_text()
layout = '\n'.join(line.split('//', 1)[0] for line in layout.splitlines())
with tempfile.TemporaryDirectory(prefix='seabios-pcir-') as tmp:
    work = Path(tmp)
    (work / 'pcir.c').write_text(stub + types[start:end] + '\n' + decl)
    (work / 'header.s').write_text(header)
    (work / 'layout.ld').write_text(layout)
    subprocess.run(['cc', '-m32', '-ffreestanding', '-fno-pie',
                    '-c', 'pcir.c', '-o', 'pcir.o'], cwd=work, check=True)
    subprocess.run(['as', '--32', 'header.s', '-o', 'header.o'],
                   cwd=work, check=True)

    def finalize(data, success, message=None):
        (work / 'raw.bin').write_bytes(data)
        out = work / 'final.bin'
        out.unlink(missing_ok=True)
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/buildrom.py'),
                                 str(work / 'raw.bin'), str(out)],
                                capture_output=True, text=True)
        assert (result.returncode == 0) == success, result.stderr
        if not success:
            assert message in result.stderr and not out.exists(), result.stderr
            return
        rom = out.read_bytes()
        assert len(rom) % 512 == 0 and rom[2] == len(rom) // 512
        assert sum(rom) % 256 == 0
        off = struct.unpack_from('<H', rom, 24)[0]
        if off:
            assert off % 4 == 0 and rom[off:off + 4] == b'PCIR'
            assert struct.unpack_from('<H', rom, off + 16)[0] == rom[2]

    for linker in ('ld', 'ld.lld'):
        subprocess.run([linker, '-m', 'elf_i386', '--fatal-warnings',
                        '--gc-sections', '-T', 'layout.ld', 'header.o',
                        'pcir.o', '-o', 'rom.elf'], cwd=work, check=True)
        subprocess.run(['objcopy', '-O', 'binary', 'rom.elf', 'rom.bin'],
                       cwd=work, check=True)
        raw = (work / 'rom.bin').read_bytes()
        off = struct.unpack_from('<H', raw, 24)[0]
        assert off % 4 == 0
        assert struct.unpack_from('<HH', raw, off + 4) == (0x1013, 0x00b8)
        finalize(raw, True)
        print(f'{linker}: PCIR offset 0x{off:x}, checksum valid')

    bad = bytearray(raw)
    struct.pack_into('<H', bad, 24, off + 1)
    finalize(bad, False, 'Unaligned PCIR')
    struct.pack_into('<H', bad, 24, 0xfffc)
    finalize(bad, False, 'outside option ROM')
    struct.pack_into('<H', bad, 24, off)
    bad[off] = 0
    finalize(bad, False, 'Invalid PCIR signature')
    struct.pack_into('<H', bad, 24, 0)
    finalize(bad, True)
print('PCI ROM alignment and finalization checks passed')
