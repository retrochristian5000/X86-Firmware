/* SPDX-License-Identifier: LGPL-3.0-or-later */
.section .text
.code16
.global _start
_start:
    cli
    xorw %ax, %ax
    movw %ax, %ss
    movw $0x7c00, %sp
    movw %ax, %ds
    movw %ax, %es
    sti
    /* Establish both cached media rates with successful reads. */
    xorw %dx, %dx
    call read
    movw $1, %dx
    call read
    /* B is 250 Kbps; writing A must restore the 500 Kbps rate. */
    movw $0xaaaa, 0x8000
    xorw %dx, %dx
    call write
    movw $0, 0x8000
    xorw %dx, %dx
    call read
    cmpw $0xaaaa, 0x8000
    jne fail
    /* A is 500 Kbps; writing B must restore the 250 Kbps rate. */
    movw $0xbbbb, 0x8000
    movw $1, %dx
    call write
    movw $0, 0x8000
    movw $1, %dx
    call read
    cmpw $0xbbbb, 0x8000
    jne fail
    movb $0x10, %al
    outb %al, $0xf4
    hlt
read:
    movw $0x0201, %ax
    jmp transfer
write:
    movw $0x0301, %ax
transfer:
    movw $0x8000, %bx
    movw $2, %cx
    int $0x13
    jc fail
    ret
fail:
    movb $0x20, %al
    outb %al, $0xf4
    hlt
.org 510
.word 0xaa55
