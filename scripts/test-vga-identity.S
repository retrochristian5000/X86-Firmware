/* One PCI Cirrus VGA identity across BIOS and resident option ROM.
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
    cld

    /* Find the sole PCI 1013:00b8 function. */
    movw $0xb102, %ax
    movw $0x1013, %dx
    movw $0x00b8, %cx
    xorw %si, %si
    int $0x1a
    jc fail
    cmpw $0x0050, %bx
    jne fail
    movw $0xb102, %ax
    movw $0x1013, %dx
    movw $0x00b8, %cx
    movw $1, %si
    int $0x1a
    jnc fail
    cmpb $0x86, %ah
    jne fail

    /* The display class search must give the same single function. */
    movw $0xb103, %ax
    movl $0x030000, %ecx
    xorw %si, %si
    int $0x1a
    jc fail
    cmpw $0x0050, %bx
    jne fail
    movw $0xb103, %ax
    movl $0x030000, %ecx
    movw $1, %si
    int $0x1a
    jnc fail
    cmpb $0x86, %ah
    jne fail

    /* Compare PCI BIOS reads with direct mechanism #1 reads. */
    movw $0xb10a, %ax
    movw $0x0050, %bx
    xorw %di, %di
    int $0x1a
    jc fail
    cmpl $0x00b81013, %ecx
    jne fail
    movw $0xcf8, %dx
    movl $0x80005000, %eax
    outl %eax, %dx
    movw $0xcfc, %dx
    inl %dx, %eax
    cmpl %ecx, %eax
    jne fail

    movw $0xb10a, %ax
    movw $0x0050, %bx
    movw $0x10, %di
    int $0x1a
    jc fail
    testl $1, %ecx
    jnz fail
    movw $0xcf8, %dx
    movl $0x80005010, %eax
    outl %eax, %dx
    movw $0xcfc, %dx
    inl %dx, %eax
    cmpl %ecx, %eax
    jne fail
    andl $0xfffffff0, %eax
    jz fail

    /* A BIOS command write must gate the legacy PCI VGA I/O ports. */
    movw $0xb109, %ax
    movw $0x0050, %bx
    movw $4, %di
    int $0x1a
    jc fail
    movw %cx, saved_command
    andw $3, %cx
    cmpw $3, %cx
    jne fail
    movw $0x3c4, %dx
    movb $6, %al
    outb %al, %dx
    inb %dx, %al
    cmpb $6, %al
    jne fail
    movw saved_command, %cx
    andw $0xfffe, %cx
    movw $0xb10c, %ax
    movw $0x0050, %bx
    movw $4, %di
    int $0x1a
    jc fail
    movw $0x3c4, %dx
    inb %dx, %al
    cmpb $0xff, %al
    jne fail
    movw saved_command, %cx
    movw $0xb10c, %ax
    movw $0x0050, %bx
    movw $4, %di
    int $0x1a
    jc fail
    movw $0x3c4, %dx
    inb %dx, %al
    cmpb $6, %al
    jne fail

    /* INT 10h should point at the selected VGA ROM, not an ISA ROM. */
    movw 0x42, %ax
    cmpw $0xc000, %ax
    jne fail
    movw %ax, %es
    cmpw $0xaa55, %es:0
    jne fail
    cmpw $0, %es:0x1a
    jne fail
    movw %es:0x18, %di
    testw %di, %di
    jz fail
    testw $3, %di
    jnz fail
    cmpl $0x52494350, %es:(%di)
    jne fail
    cmpl $0x00b81013, %es:4(%di)
    jne fail
    cmpb $0, %es:13(%di)
    jne fail
    cmpw $0x0300, %es:14(%di)
    jne fail
    movb $0x10, %al
    outb %al, $0xf4
    hlt
fail:
    movb $0x20, %al
    outb %al, $0xf4
    hlt
saved_command:
    .word 0
.org 510
.word 0xaa55
