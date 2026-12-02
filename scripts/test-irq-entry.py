#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Verify NASM entry ABI, fixed sections and the 32-bit C-call relocation."""
import pathlib
import shutil
import struct
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Reference bytes from the corresponding GAS ENTRY and ENTRY_ARG_ST
# expansions. Normalize equivalent address/operand prefix ordering and
# the two register-to-register MOV encodings NASM may choose.
NMI = bytes.fromhex(
    'fa fc 66 50 66 51 66 52 06 1e 8c d0 8e d8 66 54 '
    '66 0f b7 e4 66 e8 fc ff ff ff 66 5c 1f 07 66 5a 66 59 66 58 cf')
ARG = bytes.fromhex(
    'fa fc 66 51 66 52 66 53 66 55 66 56 66 57 06 1e '
    '8c d1 8e d9 66 89 e3 66 0f b7 e4 '
    '67 66 8b 4c 24 1c 67 66 89 44 24 1c '
    '66 89 e0 66 ff d1 66 89 dc 1f 07 66 5f 66 5e '
    '66 5d 66 5b 66 5a 66 59 66 58 cf')


def verify(path):
    data = path.read_bytes()
    assert data[:6] == b'\x7fELF\x01\x01'
    assert struct.unpack_from('<HH', data, 16) == (1, 3)
    shoff = struct.unpack_from('<I', data, 32)[0]
    entsize, count, stridx = struct.unpack_from('<HHH', data, 46)
    sections = [struct.unpack_from('<10I', data, shoff + i * entsize)
                for i in range(count)]

    def contents(s):
        return data[s[4]:s[4] + s[5]]

    def string(table, off):
        return table[off:table.index(b'\0', off)].decode('ascii')

    names = [string(contents(sections[stridx]), s[0]) for s in sections]
    nmi, arg = [names.index(n) for n in
                ('.fixedaddr.0xe2c3', '.text.asm.irqentry_arg')]
    for i in (nmi, arg):
        assert sections[i][1:3] == (1, 6)
        assert sections[i][8] == 1
    assert contents(sections[nmi]) == NMI
    code = contents(sections[arg])
    for alt, canonical in (('66 67', '67 66'), ('66 8b dc', '66 89 e3'),
                           ('66 8b c4', '66 89 e0'),
                           ('66 8b e3', '66 89 dc')):
        code = code.replace(bytes.fromhex(alt), bytes.fromhex(canonical))
    assert code == ARG, code.hex(' ')

    symtab = next(s for s in sections if s[1] == 2)
    strings = contents(sections[symtab[6]])
    symbols = [struct.unpack_from('<IIIBBH', contents(symtab), off)
               for off in range(0, symtab[5], symtab[9])]
    named = {string(strings, sym[0]): (i, sym)
             for i, sym in enumerate(symbols) if sym[0]}
    for name, index in (('entry_02', nmi), ('irqentry_arg', arg)):
        _, sym = named[name]
        assert sym[1] == 0 and sym[3] >> 4 == 1 and sym[5] == index
    handler, sym = named['handle_02']
    assert sym[5] == 0  # SHN_UNDEF
    rel = [s for s in sections if s[1] in (4, 9) and s[7] in (nmi, arg)]
    assert len(rel) == 1 and rel[0][1] == 9 and rel[0][7] == nmi
    assert contents(rel[0]) == struct.pack('<II', 0x16, handler << 8 | 2)


def main():
    nasm = shutil.which('nasm')
    if nasm is None:
        raise SystemExit('NASM is required for the IRQ entry object test')
    with tempfile.TemporaryDirectory(prefix='seabios-entry-') as tmp:
        obj = pathlib.Path(tmp) / 'entry.o'
        subprocess.run([nasm, '-f', 'elf32', '-I' + str(ROOT / 'src') + '/',
                        '-o', str(obj), str(ROOT / 'src/irq-entry.asm')],
                       check=True)
        verify(obj)
        print('Verified NMI ENTRY and caller-stack IRQ ENTRY_ARG_ST ABI')


if __name__ == '__main__':
    main()
