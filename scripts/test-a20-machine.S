/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Direct AT/PS2 A20 paths on the combined-gate PC profile. */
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
    movw $0xffff, %ax
    movw %ax, %es
    /* Establish distinct low and high words with both sources enabled. */
    movb $0xdf, %al
    outb %al, $0x64
    inb $0x92, %al
    andb $0xfe, %al
    orb $2, %al
    outb %al, $0x92
    movw $0x1357, 0x7000
    movw $0x2468, %es:0x7010
    call check_on
    /* Disable fast source only: keyboard still owns A20. */
    inb $0x92, %al
    andb $0xfc, %al
    outb %al, $0x92
    call check_on
    /* AT D1 output-port writes, with reset line kept inactive. */
    movb $0xd1, %al
    outb %al, $0x64
    movb $0x01, %al
    outb %al, $0x60
    call check_off
    movb $0xd1, %al
    outb %al, $0x64
    movb $0x03, %al
    outb %al, $0x60
    call check_on
    /* Alternate direct controller commands. */
    movb $0xdd, %al
    outb %al, $0x64
    call check_off
    /* PS/2 fast A20, while the controller latch is low. */
    inb $0x92, %al
    andb $0xfe, %al
    orb $2, %al
    outb %al, $0x92
    call check_on
    movb $0xdf, %al
    outb %al, $0x64
    movb $0xdd, %al
    outb %al, $0x64
    call check_on
    inb $0x92, %al
    andb $0xfc, %al
    outb %al, $0x92
    call check_off
    movb $0xdf, %al
    outb %al, $0x64
    call check_on
    movb $0x10, %al
    jmp finish
check_on:
    cmpw $0x1357, 0x7000
    jne fail
    cmpw $0x2468, %es:0x7010
    jne fail
    ret
check_off:
    cmpw $0x1357, 0x7000
    jne fail
    cmpw $0x1357, %es:0x7010
    jne fail
    ret
fail:
    movb $0x11, %al
finish:
    movw $0xf4, %dx
    outb %al, %dx
    hlt
.org 510
.word 0xaa55
