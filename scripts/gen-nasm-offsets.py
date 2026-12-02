#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Translate the compiler-generated bregs offsets for NASM."""
import pathlib
import re
import sys

# This ABI is shared with the stack-based PUSHBREGS macros. A changed C
# layout must fail rather than silently mix incompatible register frames.
EXPECTED = {
    'BREGS_ds': 0, 'BREGS_es': 2, 'BREGS_edi': 4, 'BREGS_esi': 8,
    'BREGS_ebp': 12, 'BREGS_ebx': 16, 'BREGS_edx': 20,
    'BREGS_ecx': 24, 'BREGS_eax': 28, 'BREGS_code': 32,
    'BREGS_flags': 36,
}


def convert(header):
    offsets = {}
    for line in header.splitlines():
        match = re.match(r'^\s*#define\s+(BREGS_\w+)\s+([^\s]+)', line)
        if match:
            name, value = match.groups()
            if name in offsets:
                raise ValueError(f'duplicate offset: {name}')
            offsets[name] = int(value, 0)
    if offsets != EXPECTED:
        raise ValueError(f'incompatible bregs offsets: {offsets!r}')
    return '; Generated from asm-offsets.h; do not edit.\n' + ''.join(
        f'%define {name} {offsets[name]}\n' for name in EXPECTED)


def main():
    source, destination = map(pathlib.Path, sys.argv[1:])
    # Validate before touching a previous successful output.
    result = convert(source.read_text(encoding='utf-8'))
    destination.write_text(result, encoding='utf-8')


if __name__ == '__main__':
    main()
