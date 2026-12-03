/* Boot-sector regression for published PCI IRQ Routing Table.
 * GNU-compatible i386 assembler; linked at 0x7c00.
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

    /* Real-mode query: one extra slot (device 10), seven total. */
    movw $0, 0x600
    movw $0x700, 0x602
    movw $0, 0x604
    movw $0x600, %di
    movw $0xb10e, %ax
    xorw %bx, %bx
    pushw %ds
    movw $0xf000, %dx
    movw %dx, %ds
    int $0x1a
    popw %ds
    jnc fail16
    cmpb $0x89, %ah
    jne fail16
    cmpw $112, 0x600
    jne fail16
    movw $0xb10e, %ax
    xorw %bx, %bx
    pushw %ds
    movw $0xf000, %dx
    movw %dx, %ds
    int $0x1a
    popw %ds
    jc fail16
    cmpw $0x5000, 0x760
    jne fail16
    cmpb $0x61, 0x762
    jne fail16
    cmpw $0x0c20, 0x763
    jne fail16
    cmpb $0, 0x70e       /* PIIX is on the motherboard */
    jne fail16
    cmpb $9, 0x76e       /* Virtual expansion slot for device 10 */
    jne fail16

    /* A large enough length cannot authorize a wrapping far offset. */
    movw $112, 0x600
    movw $0xfff0, 0x602
    movw $0xb10e, %ax
    xorw %bx, %bx
    movw $0x600, %di
    pushw %ds
    movw $0xf000, %dx
    movw %dx, %ds
    int $0x1a
    popw %ds
    jnc fail16
    cmpb $0x89, %ah
    jne fail16

    /* Locate the published $PIR table and verify its entries. */
    movw $0xf000, %ax
    movw %ax, %es
    xorw %di, %di
pir_scan:
    cmpl $0x52495024, %es:(%di)
    je pir_found
    addw $16, %di
    jnc pir_scan
    jmp fail16
pir_found:
    cmpw $0x0100, %es:4(%di)
    jne fail16
    cmpw $144, %es:6(%di)
    jne fail16
    cmpl $0x70008086, %es:12(%di)
    jne fail16
    movw %di, %si
    movw $144, %cx
    xorw %ax, %ax
pir_sum:
    addb %es:(%si), %al
    incw %si
    loop pir_sum
    testb %al, %al
    jnz fail16
    addw $32, %di
    movw $0x700, %si
    movw $112, %cx
    repe cmpsb
    jne fail16

    movb $0x10, %al
    outb %al, $0xf4
    hlt

fail16:
    movb $0x20, %al
    outb %al, $0xf4
    hlt
.org 510
.word 0xaa55
