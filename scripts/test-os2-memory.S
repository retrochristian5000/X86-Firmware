/* SPDX-License-Identifier: LGPL-3.0-or-later */
.section .text
.code16
.global _start
_start:
    ljmp $0, $start
start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $0x7c00, %sp
    sti
    movw $0x8800, %ax
    int $0x15
    jc fail
    .if OS2_MODE
    cmpw $0x3c00, %ax
    .else
    cmpw $0xfc00, %ax
    .endif
    jne fail
    movw $0xe801, %ax
    int $0x15
    jc fail
    cmpw $0x3c00, %ax
    jne fail
    cmpw %ax, %cx
    jne fail
    cmpw %bx, %dx
    jne fail
    cmpw $768, %bx
    jbe fail
    movw %bx, high
    movl $0xdeade881, %eax
    movl $0xbeef0000, %ebx
    movl $0xabcd0000, %ecx
    movl $0xfedc0000, %edx
    int $0x15
    jc fail
    cmpl $0x3c00, %eax
    jne fail
    cmpl %eax, %ecx
    jne fail
    cmpl %ebx, %edx
    jne fail
    movzwl high, %eax
    cmpl %eax, %ebx
    jne fail
    movb $0x10, %al
    jmp exit
fail:
    movb $0x20, %al
exit:
    outb %al, $0xf4
    cli
    hlt
high:
    .word 0
.org 510
.word 0xaa55
