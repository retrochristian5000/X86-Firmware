/* Cross-check PCI and motherboard resource discovery for Windows 9x.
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

    /* PCI BIOS and direct configuration space must identify the card. */
    movw $0xb102, %ax
    movw $0x1013, %dx
    movw $0x00b8, %cx
    xorw %si, %si
    int $0x1a
    jc fail
    cmpw $0x0050, %bx
    jne fail
    movw $0xcf8, %dx
    movl $0x80005000, %eax
    outl %eax, %dx
    movw $0xcfc, %dx
    inl %dx, %eax
    cmpl $0x00b81013, %eax
    jne fail

    /* Find the checksummed runtime PnP header, not the BBS header. */
    movw $0xf000, %ax
    movw %ax, %es
    xorw %di, %di
scan:
    cmpl $0x506e5024, %es:(%di)
    jne next
    cmpw $0x2110, %es:4(%di)
    jne next
    movw %di, %si
    movw $33, %cx
    xorb %al, %al
sum:
    addb %es:(%si), %al
    incw %si
    loop sum
    testb %al, %al
    jz found
next:
    addw $16, %di
    cmpw $0xffd0, %di
    jbe scan
    jmp fail
found:
    movw %es:13(%di), %ax
    movw %ax, entry
    movw %es:15(%di), %ax
    movw %ax, entry+2
    movw %es:27(%di), %ax
    movw %ax, bios_ds

    /* The PCI root owns CF8-CFF, not the VGA card or its BARs. */
    movb $0, 0x600
    movw $0xaaaa, 0x61a
    movw $0x610, %di
    movw $1, %cx
    call get_node
    testw %ax, %ax
    jne fail
    cmpb $1, 0x600
    jne fail
    cmpw $26, 0x610
    jne fail
    cmpl $0x030ad041, 0x613
    jne fail
    cmpl $0x0cf80147, 0x61c
    jne fail
    cmpl $0x08010cf8, 0x620
    jne fail
    cmpw $0x79, 0x624
    jne fail
    cmpw $0x79, 0x626
    jne fail
    cmpw $0x79, 0x628
    jne fail

    /* Reject a request for both current and boot configuration. */
    movb $0, 0x600
    movw $0x5a5a, 0x610
    movw $0x610, %di
    movw $3, %cx
    call get_node
    cmpw $0x84, %ax
    jne fail
    cmpb $0, 0x600
    jne fail
    cmpw $0x5a5a, 0x610
    jne fail

    /* A 26-byte result cannot fit at offset FFF0h. */
    movw $0xfff0, %di
    movw $1, %cx
    call get_node
    cmpw $0x8c, %ax
    jne fail
    cmpb $0, 0x600
    jne fail

    /* The PCI device is still present after motherboard enumeration. */
    movw $0xcf8, %dx
    movl $0x80005000, %eax
    outl %eax, %dx
    movw $0xcfc, %dx
    inl %dx, %eax
    cmpl $0x00b81013, %eax
    jne fail
    movb $0x10, %al
    outb %al, $0xf4
    hlt

get_node:
    pushw bios_ds
    pushw %cx
    pushw $0
    pushw %di
    pushw $0
    pushw $0x600
    pushw $1
    lcall *entry
    addw $14, %sp
    ret
fail:
    movb $0x20, %al
    outb %al, $0xf4
    hlt
entry:
    .long 0
bios_ds:
    .word 0
.org 510
.word 0xaa55
