; SPDX-License-Identifier: LGPL-3.0-or-later
; Derived from romlayout.S and entryfuncs.S (Kevin O'Connor).
CPU 386
BITS 16
%include "asm-offsets.inc"
%include "entryfuncs.inc"

%if BREGS_code != PUSHBREGS_SIZE || BREGS_flags != PUSHBREGS_SIZE + 4
    %error Unexpected bregs return-frame layout
%endif

extern _zonelow_seg
extern StackPos

section .text.asm.__farcall16 progbits alloc exec nowrite align=1
global __farcall16
__farcall16:
    push ebp
    push eax
    push edx
    mov ds, dx
    push cs
    push word .returned
    push word [eax + BREGS_flags]
    push dword [eax + BREGS_code]
    BIOS_RESTOREBREGS_DSEAX
    iret
.returned:
    pushf
    cli
    cld
    push ds
    push eax
    mov ds, [esp + 8]
    mov eax, [esp + 12]
    BIOS_SAVEBREGS_POP_DSEAX
    pop word [eax + BREGS_flags]
    mov cx, ss
    mov ds, cx
    pop edx
    pop eax
    pop ebp
    o32 ret

section .text.asm.irqentry_extrastack progbits alloc exec nowrite align=1
global irqentry_extrastack
irqentry_extrastack:
    cli
    cld
    push ds
    push eax
    mov eax, _zonelow_seg
    mov ds, ax
    mov eax, [word StackPos]
    sub eax, byte PUSHBREGS_SIZE + 8
    BIOS_SAVEBREGS_POP_DSEAX
    pop ecx
    mov [eax + PUSHBREGS_SIZE], esp
    mov [eax + PUSHBREGS_SIZE + 4], ss

    mov dx, ds
    mov ss, dx
    mov esp, eax
    call ecx

    mov eax, esp
    mov ss, [eax + PUSHBREGS_SIZE + 4]
    mov esp, [eax + PUSHBREGS_SIZE]
    BIOS_RESTOREBREGS_DSEAX
    iret

section .text.asm.irqentry_arg_extrastack progbits alloc exec nowrite align=1
global irqentry_arg_extrastack
irqentry_arg_extrastack:
    cli
    cld
    push ds
    push eax
    mov eax, _zonelow_seg
    mov ds, ax
    mov eax, [word StackPos]
    sub eax, byte PUSHBREGS_SIZE + 16
    BIOS_SAVEBREGS_POP_DSEAX
    pop ecx
    mov [eax + PUSHBREGS_SIZE + 8], esp
    mov [eax + PUSHBREGS_SIZE + 12], ss
    pop dword [eax + BREGS_code]
    pop word [eax + BREGS_flags]

    mov dx, ds
    mov ss, dx
    mov esp, eax
    call ecx

    mov eax, esp
    mov ss, [eax + PUSHBREGS_SIZE + 12]
    mov esp, [eax + PUSHBREGS_SIZE + 8]
    pop edx
    pop dx
    push word [eax + BREGS_flags]
    push dword [eax + BREGS_code]
    BIOS_RESTOREBREGS_DSEAX
    iret

section .note.GNU-stack noalloc noexec nowrite progbits
