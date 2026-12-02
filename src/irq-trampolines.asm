; SPDX-License-Identifier: LGPL-3.0-or-later
; IRQ trampolines derived from romlayout.S (Kevin O'Connor).
; A far caller supplies CS:IP. INT creates its own FLAGS:CS:IP
; frame, which the interrupt handler consumes with IRET. RETF
; then consumes the original far-call frame, leaving returned flags.
CPU 386
BITS 16

%macro IRQ_TRAMPOLINE 3
section %1 progbits alloc exec nowrite align=1
global %2
%2:
    int %3
    retf
%endmacro

IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x02, irq_trampoline_0x02, 0x02
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x05, irq_trampoline_0x05, 0x05
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x10, irq_trampoline_0x10, 0x10
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x13, irq_trampoline_0x13, 0x13
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x15, irq_trampoline_0x15, 0x15
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x16, irq_trampoline_0x16, 0x16
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x18, irq_trampoline_0x18, 0x18
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x19, irq_trampoline_0x19, 0x19
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x1b, irq_trampoline_0x1b, 0x1b
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x1c, irq_trampoline_0x1c, 0x1c
IRQ_TRAMPOLINE .text.asm.irq_trampoline_0x4a, irq_trampoline_0x4a, 0x4a

section .note.GNU-stack noalloc noexec nowrite progbits
