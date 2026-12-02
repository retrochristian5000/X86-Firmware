; SPDX-License-Identifier: LGPL-3.0-or-later
; Derived from entryfuncs.S, Copyright (C) 2008-2014 Kevin O'Connor.
; These macros implement the SeaBIOS 16-bit C ABI. Use under BITS 16.
%ifndef SEABIOS_ENTRYFUNCS_INC
%define SEABIOS_ENTRYFUNCS_INC

%define PUSHBREGS_SIZE 32

%macro BIOS_PUSHBREGS 0
    push eax
    push ecx
    push edx
    push ebx
    push ebp
    push esi
    push edi
    push es
    push ds
%endmacro

%macro BIOS_POPBREGS 0
    pop ds
    pop es
    pop edi
    pop esi
    pop ebp
    pop ebx
    pop edx
    pop ecx
    pop eax
%endmacro

; No bregs argument; preserve volatile C registers and original ESP.
%macro BIOS_ENTRY 1
    cli
    cld
    push eax
    push ecx
    push edx
    push es
    push ds
    mov ax, ss
    mov ds, ax
    push esp
    movzx esp, sp
    call dword %1
    pop esp
    pop ds
    pop es
    pop edx
    pop ecx
    pop eax
%endmacro

; Handler address was pushed as a dword by the vector stub. Reuse that
; slot for EAX so the bregs layout is identical to BIOS_PUSHBREGS.
%macro BIOS_ENTRY_ARG_ST 0
    cli
    cld
    push ecx
    push edx
    push ebx
    push ebp
    push esi
    push edi
    push es
    push ds
    mov cx, ss
    mov ds, cx
    mov ebx, esp
    movzx esp, sp
    mov ecx, [esp + PUSHBREGS_SIZE - 4]
    mov [esp + PUSHBREGS_SIZE - 4], eax
    mov eax, esp
    call ecx
    mov esp, ebx
    BIOS_POPBREGS
%endmacro

%endif
