#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check NASM segmented entries against the original GAS instruction ABI."""
import pathlib
import shutil
import struct
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRAME = bytes.fromhex(
    'fa fc 50 51 52 53 55 56 57 66 06 66 1e 66 8c d0 '
    '8e d8 89 e0 e8 fc ff ff ff 66 1f 66 07 5f 5e 5d 5b 5a 59 58')
TAIL = bytes.fromhex('0f a9 9d cb')
ENTRIES = {
    'entry_apm32': (bytes.fromhex('9c 0f a8 0e 83 04 24 10 0f a9'),
                    '_cfunc32seg_handle_apm'),
    'entry_pcibios32': (bytes.fromhex('9c 0f a8 1e 0f a9'),
                        '_cfunc32seg_handle_pcibios'),
}


def verify(path):
    data = path.read_bytes()
    assert data[:6] == b'\x7fELF\x01\x01', path
    assert struct.unpack_from('<HH', data, 16) == (1, 3), path
    shoff = struct.unpack_from('<I', data, 32)[0]
    entsize, count, stridx = struct.unpack_from('<HHH', data, 46)
    sections = [struct.unpack_from('<10I', data, shoff + i * entsize)
                for i in range(count)]

    def contents(s):
        return data[s[4]:s[4] + s[5]]

    def string(table, off):
        return table[off:table.index(b'\0', off)].decode('ascii')

    names = [string(contents(sections[stridx]), s[0]) for s in sections]
    symtab = next(s for s in sections if s[1] == 2)
    strings = contents(sections[symtab[6]])
    symbols = [struct.unpack_from('<IIIBBH', contents(symtab), off)
               for off in range(0, symtab[5], symtab[9])]
    named = {string(strings, sym[0]): (i, sym)
             for i, sym in enumerate(symbols) if sym[0]}
    for name, (head, target) in ENTRIES.items():
        idx = names.index('.text.asm.' + name)
        section = sections[idx]
        assert section[1:3] == (1, 6) and section[8] == 1, name
        code = contents(section)
        # MOV EAX,ESP has two equivalent register-direct encodings.
        code = code.replace(bytes.fromhex('8b c4'), bytes.fromhex('89 e0'))
        assert code == head + FRAME + TAIL, (name, code.hex(' '))
        _, sym = named[name]
        assert sym[1] == 0 and sym[3] >> 4 == 1 and sym[5] == idx, name
        handler, sym = named[target]
        assert sym[5] == 0, target
        rel = [s for s in sections if s[1] in (4, 9) and s[7] == idx]
        assert len(rel) == 1 and rel[0][1] == 9, name
        assert contents(rel[0]) == struct.pack(
            '<II', len(head) + 21, handler << 8 | 2), name


def main():
    nasm = shutil.which('nasm')
    if nasm is None:
        raise SystemExit('NASM is required for the segmented entry test')
    with tempfile.TemporaryDirectory(prefix='seabios-segmented-entry-') as tmp:
        obj = pathlib.Path(tmp) / 'entry.o'
        subprocess.run([nasm, '-f', 'elf32', '-I' + str(ROOT / 'src') + '/',
                        '-o', str(obj), str(ROOT / 'src/segmented-entry.asm')],
                       check=True)
        verify(obj)
        print('Verified APM32 and PCI BIOS32 entry ABI and relocations')


if __name__ == '__main__':
    main()
