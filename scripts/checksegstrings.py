#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Reject compiler-generated string instructions in segmented code.

String instructions (stos, movs, cmps, scas, ins) address their
destination through %es.  Segmented C code reloads %es for far accesses
(GET_BDA, GET_FARVAR, ...) and entry code leaves it as the caller's value,
so a compiler-generated block clear or copy -- for example the zeroing of
"struct bregs br = { }" -- writes to the wrong segment.  The far-memory
helpers emit their string instructions from inline asm after loading %es
themselves.  This check reads the compiler's assembly output and reports
any string instruction outside an inline-asm (#APP ... #NO_APP) block.

Usage: checksegstrings.py ASSEMBLY.s...
"""
import re
import sys

PREFIX = r'(?:(?:rep|repe|repz|repne|repnz)\s*;?\s*)?'
STRING_OP = re.compile(r'^' + PREFIX +
                       r'(stos[bwlq]?|movs[bwlq]?|cmps[bwlq]?|scas[bwlq]?'
                       r'|ins[bwl])(\s+(?P<ops>.*))?$')
MARKERS = {'#APP': True, '/APP': True, '#NO_APP': False, '/NO_APP': False}


def string_op(insn):
    m = STRING_OP.match(insn)
    if not m:
        return False
    ops = m.group('ops') or ''
    # movsbl/movswl and "movsb %al,%ax"-style forms are sign-extending
    # moves, not string instructions; those name no %es destination.
    if m.group(1).startswith('movs') and ops and '%es:' not in ops \
            and '(%di)' not in ops and '(%edi)' not in ops:
        return False
    return True


def check(path):
    bad = []
    in_asm = False
    func = '?'
    for lineno, line in enumerate(open(path, errors='replace'), 1):
        stripped = line.strip()
        if stripped in MARKERS:
            in_asm = MARKERS[stripped]
            continue
        text = stripped.split('#', 1)[0].strip()
        m = re.match(r'^([A-Za-z_.$][\w.$]*):', text)
        if m:
            if not m.group(1).startswith('.L'):
                func = m.group(1)
            text = text[m.end():].strip()
        if text and not in_asm and string_op(text):
            bad.append((lineno, func, text))
    return bad


def main():
    failed = False
    for path in sys.argv[1:]:
        for lineno, func, insn in check(path):
            print('%s:%d: %s: compiler-generated "%s" uses %%es'
                  % (path, lineno, func, insn))
            failed = True
    if failed:
        print('Segmented code must not use compiler block copies or clears;'
              ' use memset(), memcpy_far() or explicit field stores.')
        sys.exit(1)


if __name__ == '__main__':
    main()
