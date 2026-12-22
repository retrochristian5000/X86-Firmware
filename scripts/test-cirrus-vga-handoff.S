/* Cirrus standard VGA handoff test, linked at 0x7c00.
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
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
    cld

    /* Start in extended indexed graphics mode. */
    movw $0x005f, %ax
    int $0x10
    movw $0x1201, %ax
    movw $0x0031, %bx
    int $0x10
    cmpb $0x12, %al
    jne fail

    /* Custom normal palette entry, and a nondefault pixel mask. */
    movw $0x3c8, %dx
    movb $1, %al
    outb %al, %dx
    incw %dx
    movb $3, %al
    outb %al, %dx
    movb $0x15, %al
    outb %al, %dx
    movb $0x2f, %al
    outb %al, %dx
    movw $0x3c6, %dx
    movb $0x7f, %al
    outb %al, %dx

    /* Simulate a driver leaving the cursor palette selected. */
    movw $0x3c4, %dx
    movw $0x1206, %ax
    outw %ax, %dx
    movw $0x0312, %ax
    outw %ax, %dx
    movw $0x3c6, %dx
    inb %dx, %al
    inb %dx, %al
    inb %dx, %al
    inb %dx, %al

    /* DOS text mode, with palette suppression still enabled. */
    movw $0x0003, %ax
    int $0x10
    call check_cursor_lut
    movw $0x3c8, %dx
    inb %dx, %al
    movw $0x3c6, %dx
    inb %dx, %al
    cmpb $0x7f, %al
    jne fail
    movw $0x3c7, %dx
    movb $1, %al
    outb %al, %dx
    addw $2, %dx
    inb %dx, %al
    cmpb $3, %al
    jne fail
    inb %dx, %al
    cmpb $0x15, %al
    jne fail
    inb %dx, %al
    cmpb $0x2f, %al
    jne fail

    /* Permit default palette loading, then restore mode 3 again. */
    movw $0x1200, %ax
    movw $0x0031, %bx
    int $0x10
    movw $0x3c4, %dx
    movw $0x0312, %ax
    outw %ax, %dx
    movw $0x0003, %ax
    int $0x10
    call check_cursor_lut
    movw $0x3c8, %dx
    inb %dx, %al
    movw $0x3c6, %dx
    inb %dx, %al
    cmpb $0xff, %al
    jne fail
    movw $0x3c7, %dx
    movb $1, %al
    outb %al, %dx
    addw $2, %dx
    inb %dx, %al
    testb %al, %al
    jne fail
    inb %dx, %al
    testb %al, %al
    jne fail
    inb %dx, %al
    cmpb $0x2a, %al
    jne fail
    movw $0xb800, %ax
    movw %ax, %es
    cmpw $0x0720, %es:0
    jne fail
    movb $0x10, %al
    jmp done

check_cursor_lut:
    movw $0x3c4, %dx
    movb $0x12, %al
    outb %al, %dx
    incw %dx
    inb %dx, %al
    testb $3, %al
    jnz fail
    ret

fail:
    movb $0x26, %al
done:
    outb %al, $0xf4
    cli
    hlt
.org 510
.word 0xaa55
