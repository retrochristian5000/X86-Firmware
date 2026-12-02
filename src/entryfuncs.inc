; SPDX-License-Identifier: LGPL-3.0-or-later
; Derived from entryfuncs.S, Copyright (C) 2008-2014 Kevin O'Connor.
; Shared register frames work in BITS 16 and BITS 32.
; BIOS_ENTRY and BIOS_ENTRY_ARG_ST require BITS 16; BIOS_ENTRY_ARG_ESP
; requires BITS 32.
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
    ; bregs stores two 16-bit selectors, even in BITS 32.
    o16 push es
    o16 push ds
%endmacro

%macro BIOS_POPBREGS 0
    o16 pop ds
    o16 pop es
    pop edi
    pop esi
    pop ebp
    pop ebx
    pop edx
    pop ecx
    pop eax
%endmacro

; These two macros require asm-offsets.inc from the C compiler.
; DS:EAX addresses the frame. The caller pushed DS then EAX on its
; original stack. Explicit memory sizes avoid changing the POP width.
%macro BIOS_SAVEBREGS_POP_DSEAX 0
%if __BITS__ != 16
    %error BIOS_SAVEBREGS_POP_DSEAX requires BITS 16
%endif
    pop dword [eax + BREGS_eax]
    pop word [eax + BREGS_ds]
    mov [eax + BREGS_edi], edi
    mov [eax + BREGS_esi], esi
    mov [eax + BREGS_ebp], ebp
    mov [eax + BREGS_ebx], ebx
    mov [eax + BREGS_edx], edx
    mov [eax + BREGS_ecx], ecx
    mov [eax + BREGS_es], es
%endmacro

%macro BIOS_RESTOREBREGS_DSEAX 0
%if __BITS__ != 16
    %error BIOS_RESTOREBREGS_DSEAX requires BITS 16
%endif
    mov edi, [eax + BREGS_edi]
    mov esi, [eax + BREGS_esi]
    mov ebp, [eax + BREGS_ebp]
    mov ebx, [eax + BREGS_ebx]
    mov edx, [eax + BREGS_edx]
    mov ecx, [eax + BREGS_ecx]
    mov es, [eax + BREGS_es]
    push dword [eax + BREGS_eax]
    mov ds, [eax + BREGS_ds]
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

; Segmented 32-bit C entry. Do not zero-extend SP into ESP.
; The caller provides the flags/selector slots above the 32-byte frame.
%macro BIOS_ENTRY_ARG_ESP 1
%if __BITS__ != 32
    %error BIOS_ENTRY_ARG_ESP requires BITS 32
%endif
    cli
    cld
    BIOS_PUSHBREGS
    mov ax, ss
    mov ds, eax              ; selector is AX; no redundant size prefix
    mov eax, esp
    call dword %1
    BIOS_POPBREGS
%endmacro

%endif
