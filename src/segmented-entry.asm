; SPDX-License-Identifier: LGPL-3.0-or-later
; Derived from romlayout.S (Kevin O'Connor).
CPU 386
BITS 32
%include "entryfuncs.inc"

extern _cfunc32seg_handle_apm
extern _cfunc32seg_handle_pcibios

; These routines execute in a 32-bit code segment but reside in the
; SeaBIOS F-segment code16 link, just like the original GAS routines.
section .text.asm.entry_apm32 progbits alloc exec nowrite align=1
global entry_apm32
entry_apm32:
    pushfd
    push gs
    push cs
    add dword [esp], byte 16
    pop gs
    BIOS_ENTRY_ARG_ESP _cfunc32seg_handle_apm
    pop gs
    popfd
    retf

section .text.asm.entry_pcibios32 progbits alloc exec nowrite align=1
global entry_pcibios32
entry_pcibios32:
    pushfd
    push gs
    push ds
    pop gs
    BIOS_ENTRY_ARG_ESP _cfunc32seg_handle_pcibios
    pop gs
    popfd
    retf

section .note.GNU-stack noalloc noexec nowrite progbits
