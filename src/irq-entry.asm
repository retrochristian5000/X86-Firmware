; SPDX-License-Identifier: LGPL-3.0-or-later
; Derived from romlayout.S and entryfuncs.S (Kevin O'Connor).
CPU 386
BITS 16
%include "entryfuncs.inc"

extern handle_02

; The layout solver, not NASM ORG, places this at F000:E2C3.
section .fixedaddr.0xe2c3 progbits alloc exec nowrite align=1
global entry_02
entry_02:
    BIOS_ENTRY handle_02
    iret

section .text.asm.irqentry_arg progbits alloc exec nowrite align=1
global irqentry_arg
irqentry_arg:
    BIOS_ENTRY_ARG_ST
    iret

section .note.GNU-stack noalloc noexec nowrite progbits
