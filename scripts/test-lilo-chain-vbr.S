/* SPDX-License-Identifier: LGPL-3.0-or-later */
.section .text
.code16
.global _start
_start:
    cmpb $0x80, %dl
    jne fail
    cmpb $0x80, (%si)
    jne fail
    cmpl $63, 8(%si)
    jne fail
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw $0x8000, %bx
    movw $0x0201, %ax
    movw $2, %cx
    movw $0x0180, %dx
    int $0x13
    jc fail
    cmpw $expected_marker, 0x8000
    jne fail
    movw $dap, %si
    movw $0x4200, %ax
    movb $0x80, %dl
    int $0x13
    jc fail
    cmpw $1, dap_count
    jne fail
    cmpw $expected_marker, 0x8400
    jne fail
    movb $0x10, %al
    jmp exit
fail:
    movb $0x22, %al
exit:
    outb %al, $0xf4
    cli
1:  hlt
    jmp 1b
.balign 4
dap:
    .byte 16, 0
dap_count: .word 1
    .word 0x8400, 0
    .quad 64
.org 496
.word expected_marker
.org 510
.word 0xaa55
