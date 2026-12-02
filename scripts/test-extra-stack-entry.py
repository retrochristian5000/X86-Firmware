#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Compare NASM extra-stack entries to their retained GAS implementations."""
import importlib.util
import pathlib
import re
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAMES = ('__farcall16', 'irqentry_extrastack', 'irqentry_arg_extrastack')
SPEC = importlib.util.spec_from_file_location(
    'offsets', ROOT / 'scripts/gen-nasm-offsets.py')
OFFSETS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(OFFSETS)


def reference_source():
    macros = (ROOT / 'src/entryfuncs.S').read_text()
    layout = (ROOT / 'src/romlayout.S').read_text()
    pieces = ['.code16', '.set PUSHBREGS_size, 32']
    for name, val in OFFSETS.EXPECTED.items():
        pieces.append(f'.set {name}, {val}')
    for name in ('SAVEBREGS_POP_DSEAX', 'RESTOREBREGS_DSEAX', 'DECLFUNC'):
        pieces.append(re.search(r'(?m)^\s*\.macro ' + name +
                                r'\b.*?^\s*\.endm', macros, re.S | re.M)[0])
    for name in NAMES:
        # __farcall16 contains an intermediate IRET into the target;
        # its true end is the 32-bit near return after register restoration.
        terminator = 'retl' if name == '__farcall16' else 'iretw'
        block = re.search(r'(?m)^\s*DECLFUNC ' + name +
                          r'\n' + name + r':.*?^\s*' + terminator + r'\s*$',
                          layout, re.S | re.M)[0]
        pieces.append(block)
    return re.sub(r'//[^\n]*', '', '\n'.join(pieces) + '\n')


def dump(obj, name):
    out = subprocess.check_output([
        'objdump', '-dr', '--no-show-raw-insn', '-Mintel,addr16,data16',
        '-j', '.text.asm.' + name, str(obj)], text=True)
    instructions, relocs = [], []
    for line in out.splitlines():
        match = re.match(r'^\s*[0-9a-f]+:\s+(.*)$', line)
        if not match:
            continue
        text = ' '.join(match[1].split())
        if text.startswith('R_386_'):
            relocs.append(text)
        else:
            # GNU objdump may print the implicit DS on moffs operands.
            text = text.replace('DWORD PTR ds:', 'ds:')
            instructions.append(text)
    return instructions, relocs


def main():
    header = ''.join(f'#define {k} {v} /* offset */\n'
                     for k, v in OFFSETS.EXPECTED.items())
    generated = OFFSETS.convert(header)
    for invalid in (header.replace('BREGS_eax 28', 'BREGS_eax 24'),
                    header + '#define BREGS_ds 0\n',
                    header.replace('#define BREGS_flags 36 /* offset */\n', '')):
        try:
            OFFSETS.convert(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError('invalid offset header accepted')
    for tool in ('nasm', 'as', 'objdump'):
        if not shutil.which(tool):
            raise SystemExit(f'{tool} required for the extra-stack ABI test')
    with tempfile.TemporaryDirectory(prefix='seabios-extra-stack-') as tmp:
        root = pathlib.Path(tmp)
        (root / 'asm-offsets.inc').write_text(generated)
        gas = root / 'reference.s'
        gas.write_text(reference_source())
        old, new = root / 'gas.o', root / 'nasm.o'
        subprocess.run(['as', '--32', '-o', str(old), str(gas)], check=True)
        subprocess.run(['nasm', '-f', 'elf32', '-I' + str(ROOT / 'src') + '/',
                        '-I' + str(root) + '/', '-o', str(new),
                        str(ROOT / 'src/extra-stack-entry.asm')], check=True)
        for name in NAMES:
            before, after = dump(old, name), dump(new, name)
            assert before == after, (name, before, after)
        print('Verified all three NASM extra-stack/far-call entry routines')


if __name__ == '__main__':
    main()
