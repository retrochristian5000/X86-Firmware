/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* BIOS must apply the board's MIRQ0/IRQ15 wiring selection before boot. */
    .code16
    .text
    .globl _start
_start:
    cli
    movw $0xcf8, %dx
    movl $0x80000870, %eax
    outl %eax, %dx
    movw $0xcfc, %dx
    inb %dx, %al
    cmpb $MBIRQ0_EXPECT, %al
    jne failed
    movb $0x10, %al
    jmp exit
failed:
    movb $0x11, %al
exit:
    movw $0xf4, %dx
    outb %al, %dx
1:  hlt
    jmp 1b
    .org 510
    .word 0xaa55
