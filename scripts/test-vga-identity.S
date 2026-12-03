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
.org 510
.word 0xaa55
