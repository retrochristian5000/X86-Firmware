// SPDX-License-Identifier: LGPL-3.0-or-later
// Cold POST only: the PC exposes only the last 128 KiB at legacy addresses.
// No C calls, stack variables, or absolute data references before the copy.
        movl $_early_shadow_start, %edi
        cmpl $0xe0000, %edi
        jae 9f
        cmpl $0xc0000, %edi
        jb 9f

        // Require the conventional high ROM alias before changing PAM.
        movl 0xffff0, %eax
        cmpl 0xfffffff0, %eax
        jne 9f
        movl 0xffff4, %eax
        cmpl 0xfffffff4, %eax
        jne 9f

        // Intel PCI host bridge at 00:00.0; do not touch other chipsets.
        movw $0xcf8, %dx
        movl $0x80000000, %eax
        outl %eax, %dx
        movw $0xcfc, %dx
        inl %dx, %eax
        movl $0x5a, %ebx       // I440FX / 440BX PAM1
        cmpl $0x12378086, %eax
        je 1f
        cmpl $0x71928086, %eax
        je 1f
        movl $0x91, %ebx       // Q35 PAM1
        cmpl $0x29c08086, %eax
        jne 9f
1:
        // PAM1..4 cover C0000-DFFFF, two 16 KiB blocks per byte.
        // Enable only pairs intersecting the missing linked payload.
        movl %edi, %ecx
        subl $0xc0000, %ecx
        shrl $15, %ecx
        addl %ecx, %ebx
        negl %ecx
        addl $4, %ecx
2:
        movl %ebx, %eax
        andl $0xfc, %eax
        orl $0x80000000, %eax
        movw $0xcf8, %dx
        outl %eax, %dx
        movl %ebx, %edx
        andl $3, %edx
        addw $0xcfc, %dx
        movb $0x33, %al
        outb %al, %dx
        incl %ebx
        loop 2b

        // Copy exactly the linked bytes, not the preceding ROM padding.
        leal 0xfff00000(%edi), %esi
        movl $0xe0000, %ecx
        subl %edi, %ecx
        cld
        rep movsb
9:
        movl $_cfunc32flat_handle_post, %edx
        jmp *%edx
