/* SPDX-License-Identifier: LGPL-3.0-or-later */
.section .text
.code16
.global _start
_start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $0x7c00, %sp
    cld
    movw $0x7c00, %si
    movw $0x600, %di
    movw $256, %cx
    rep movsw
    ljmp $0, $relocated
relocated:
    cmpb $0x80, %dl
    jne fail
.if swap_drives
    movl 0x4c, %eax
    movl %eax, old13
    movw $swap13, 0x4c
    movw $0, 0x4e
.endif
    sti
    movw $0x55aa, %bx
    movw $0x4100, %ax
    movb $0x80, %dl
    int $0x13
    jc fail
    cmpw $0xaa55, %bx
    jne fail
    testw $1, %cx
    jz fail
    movw $dap, %si
    movw $0x4200, %ax
    movb $0x80, %dl
    int $0x13
    jc fail
    cmpw $1, dap_count
    jne fail
    cmpw $0xaa55, 0x7dfe
    jne fail
    cmpw $expected_marker, 0x7df0
    jne fail
    movw $partition, %si
    movb $0x80, %dl
    ljmp $0, $0x7c00
/* Minimal read-only drive mapping model, not LILO's own handler. */
swap13:
    cmpb $0x80, %dl
    je 1f
    cmpb $0x81, %dl
    jne 2f
1:  xorb $1, %dl
2:  ljmp *%cs:old13
fail:
    movb $0x21, %al
    outb %al, $0xf4
    cli
3:  hlt
    jmp 3b
old13: .long 0
.balign 4
dap:
    .byte 16, 0
dap_count: .word 1
    .word 0x7c00, 0
    .quad 63
.org 446
partition:
    .byte 0x80, 1, 1, 0, 0x06, 1, 63, 0
    .long 63, 63
.org 510
.word 0xaa55
