/* SPDX-License-Identifier: LGPL-3.0-or-later */
.section .text
.code16
.global _start
_start:
    jmp entry
    nop
    .ascii "WHPFAT12"
    .word 512
    .byte 1
    .word 1
    .byte 2
    .word 224, 2880
    .byte 0xf0
    .word 9, 18, 2
    .long 0, 0
entry:
    cli
    xorw %ax, %ax
    movw %ax, %ss
    movw $0x7c00, %sp
    movw %ax, %ds
    movw %ax, %es
    sti
    movb %dl, drive
    cld
    /* Caller memory is deliberately filled with a known value. */
    movw $0x8000, %di
    movw $1536, %cx
    movw $0x5a5a, %ax
    rep stosw
    movw $0x0406, %ax
    movw $2, %cx
    xorw %dx, %dx
    movb drive, %dl
    movw $0x8000, %bx
    int $0x13
.if EXPECT_ERROR
    jnc fail
    cmpb $4, %al
    jne fail
    testb %ah, %ah
    jz fail
.else
    jc fail
    cmpb $6, %al
    jne fail
.endif
    movw $0x8000, %di
    movw $1536, %cx
    movw $0x5a5a, %ax
    repe scasw
    jne fail
    movb $0x10, %al
    outb %al, $0xf4
    hlt
fail:
    movb $0x20, %al
    outb %al, $0xf4
    hlt
drive: .byte 0
.org 510
.word 0xaa55
