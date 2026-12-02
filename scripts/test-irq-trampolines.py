#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check the NASM IRQ trampoline bytes, section layout and symbol ABI."""
import pathlib
import shutil
import struct
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
VECTORS = (0x02, 0x05, 0x10, 0x13, 0x15, 0x16, 0x18, 0x19,
           0x1b, 0x1c, 0x4a)


def verify(path):
    data = path.read_bytes()
    assert data[:6] == b'\x7fELF\x01\x01', path
    assert struct.unpack_from('<HH', data, 16) == (1, 3), path
    shoff = struct.unpack_from('<I', data, 32)[0]
    shentsize, shnum, shstrndx = struct.unpack_from('<HHH', data, 46)
    sections = [struct.unpack_from('<10I', data, shoff + i * shentsize)
                for i in range(shnum)]

    def contents(section):
        return data[section[4]:section[4] + section[5]]

    def string(table, offset):
        return table[offset:table.index(b'\0', offset)].decode('ascii')

    names = [string(contents(sections[shstrndx]), s[0]) for s in sections]
    expected = {f'irq_trampoline_0x{v:02x}': v for v in VECTORS}
    found = {}
    for s in sections:
        if s[1] != 2:  # SHT_SYMTAB
            continue
        strings = contents(sections[s[6]])
        for off in range(0, s[5], s[9]):
            name, value, size, info, other, index = struct.unpack_from(
                '<IIIBBH', contents(s), off)
            name = string(strings, name)
            if not name.startswith('irq_trampoline_'):
                continue
            assert name in expected and name not in found, name
            assert info >> 4 == 1 and value == 0, name  # STB_GLOBAL
            assert 0 < index < len(sections), name
            section = sections[index]
            assert names[index] == '.text.asm.' + name, name
            assert section[1:3] == (1, 6), name  # PROGBITS, ALLOC|EXEC
            assert section[8] == 1, name
            assert contents(section) == bytes((0xcd, expected[name], 0xcb)), name
            found[name] = index
    assert found.keys() == expected.keys(), (path, found.keys())
    # These stubs have no relocation-bearing operands.
    for section in sections:
        if section[1] in (4, 9):  # SHT_RELA or SHT_REL
            assert section[7] not in found.values(), path


def main():
    nasm = shutil.which('nasm')
    if nasm is None:
        raise SystemExit('NASM is required for the IRQ object test')
    with tempfile.TemporaryDirectory(prefix='seabios-irq-') as tmp:
        obj = pathlib.Path(tmp) / 'irq.o'
        subprocess.run([nasm, '-f', 'elf32', '-o', str(obj),
                        str(ROOT / 'src/irq-trampolines.asm')], check=True)
        verify(obj)
        print('Verified 11 IRQ trampolines: 33 opcode bytes, ELF32 ABI')


if __name__ == '__main__':
    main()
