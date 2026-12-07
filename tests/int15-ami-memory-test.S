/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* Boot-sector smoke test for a 128 MiB QEMU guest, AMI extensions on. */
    .code16
    .text
    .globl _start
_start:
    ljmp $0, $start
start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %ss
    movw $0x7c00, %sp
    movl $0x1234da88, %eax
    movl $0x56780000, %ebx
    movl $0x9abc5500, %ecx
    movl $0x11223344, %edx
    stc
    int $0x15
    jc fail
    cmpl $0x12340000, %eax
    jne fail
    cmpl $0x11223344, %edx
    jne fail
    cmpl $0x9abc5501, %ecx
    jne fail
    shrl $16, %ebx
    cmpw $0x5678, %bx
    jne fail
    movw $0xda89, %ax
    clc
    int $0x15
    jnc fail
    cmpb $0x86, %ah
    jne fail
    movb $0x10, %al
    jmp exit
fail:
    movb $0x11, %al
exit:
    movw $0xf4, %dx
    outb %al, %dx
1:  hlt
    jmp 1b
    .org 510
    .word 0xaa55
