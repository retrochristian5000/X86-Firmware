/* SPDX-License-Identifier: GPL-2.0-or-later */
/* DOS-style A20 and HMA alias probe; no guest OS required. */
.code16
.global _start
.text
_start:
    ljmp $0, $start
start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %ss
    movw $0x7c00, %sp
    cld
    movw $0xffff, %ax
    movw %ax, %es
    sti

    movw $0x2401, %ax
    int $0x15
    jc fail
    movw $0x2402, %ax
    int $0x15
    jc fail
    cmpw $1, %ax
    jne fail
    movw $0x1234, 0x7000
    movw $0xabcd, %es:0x7010
    cmpw $0x1234, 0x7000
    jne fail

    movw $0x2400, %ax
    int $0x15
    jc fail
    movw $0x2402, %ax
    int $0x15
    jc fail
    testw %ax, %ax
    jnz fail
    cmpw $0x1234, %es:0x7010
    jne fail
    movw $0x5678, %es:0x7010
    cmpw $0x5678, 0x7000
    jne fail

    movw $0x2401, %ax
    int $0x15
    jc fail
    movw $0x2402, %ax
    int $0x15
    jc fail
    cmpw $1, %ax
    jne fail
    cmpw $0xabcd, %es:0x7010
    jne fail
    cmpw $0x5678, 0x7000
    jne fail
    movb $0x10, %al
    jmp finish
fail:
    movb $0x11, %al
finish:
    movw $0xf4, %dx
    outb %al, %dx
    cli
    hlt
.org 510
.word 0xaa55
