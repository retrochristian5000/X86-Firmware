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
    call read_floppy
    testb $0x10, 0x490
    jz fail
    /* AH=0Dh must reset only the fixed disk. */
    movw $0x0d00, %ax
    movw $0x80, %dx
    int $0x13
.if HAVE_HD
    jc fail
.else
    jnc fail
.endif
    testb $0x10, 0x490
    jz fail
    /* AH=00h resets both, even for an absent fixed disk. */
    xorw %ax, %ax
    movw $0x80, %dx
    int $0x13
.if HAVE_HD
    jc fail
    testb %ah, %ah
    jnz fail
.else
    jnc fail
    cmpb $1, %ah
    jne fail
.endif
    cmpw $0, 0x490
    jne fail
    testb $3, 0x43e
    jnz fail
    cmpb $0, 0x441
    jne fail
    call read_floppy
    testb $0x10, 0x490
    jz fail
    movb $0x10, %al
    outb %al, $0xf4
    hlt
read_floppy:
    movw $0, 0x8000
    movw $0x0201, %ax
    movw $0x8000, %bx
    movw $2, %cx
    xorw %dx, %dx
    int $0x13
    jc fail
    cmpw $0xa55a, 0x8000
    jne fail
    ret
fail:
    movb $0x20, %al
    outb %al, $0xf4
    hlt
.org 510
.word 0xaa55
