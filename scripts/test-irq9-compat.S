/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* Exercise the actual IRQ9 -> INT 0Ah BIOS redirection via the PM timer. */
.code16
.text
.globl _start
_start:
    ljmp $0, $boot
boot:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $0x7000, %sp
    cld

    /* Save the BIOS's default IRQ2 vector and install a legacy handler. */
    movl 0x28, %eax
    movl %eax, old_irq2
    movw $legacy_irq2, 0x28
    movw $0, 0x2a

    /* Locate PIIX4-compatible PM function, irrespective of PCI slot. */
    movl $0x80000000, %ebx
1:  movw $0xcf8, %dx
    movl %ebx, %eax
    outl %eax, %dx
    movw $0xcfc, %dx
    inl %dx, %eax
    cmpl $0x71138086, %eax
    je 2f
    addl $0x100, %ebx
    cmpl $0x80010000, %ebx
    jb 1b
    movb $0x21, %al
    jmp fail
2:  movw $0xcf8, %dx
    leal 0x40(%ebx), %eax
    outl %eax, %dx
    movw $0xcfc, %dx
    inl %dx, %eax
    andw $0xffc0, %ax
    jz no_pm
    movw %ax, pm_base

    /* Mask all IRQs except master cascade and slave IRQ9. */
    movb $0xfb, %al
    outb %al, $0x21
    movb $0xfd, %al
    outb %al, $0xa1
    movw $0x4d1, %dx
    inb %dx, %al
    orb $2, %al
    outb %al, %dx

    /* Clear pending timer status, then enable a real timer SCI. */
    movw pm_base, %dx
    movw $1, %ax
    outw %ax, %dx
    addw $2, %dx
    outw %ax, %dx
    movw $0x5a5a, %ax
    sti
    hlt
    cli
    cmpw $0x5a5a, %ax
    jne bad_ax
    cmpb $1, called
    jne bad_callback
    movb $0x10, %al
    jmp exit
no_pm:
    movb $0x22, %al
    jmp fail
bad_ax:
    movb $0x23, %al
    jmp fail
bad_callback:
    movb $0x24, %al
fail:
exit:
    outb %al, $0xf4
    cli
    hlt
    jmp exit

legacy_irq2:
    cmpw $0x5a5a, %ax
    jne bad_ax
    pusha
    pushw %ds
    xorw %ax, %ax
    movw %ax, %ds
    incb called
    /* Slave IRQ9 must have been acknowledged, master cascade still active. */
    movb $0x0b, %al
    outb %al, $0xa0
    inb $0xa0, %al
    testb $2, %al
    jnz bad_slave
    movb $0x0b, %al
    outb %al, $0x20
    inb $0x20, %al
    testb $4, %al
    jz bad_master
    /* Deassert the level source before doing the master EOI. */
    movw pm_base, %dx
    inw %dx, %ax
    testw $1, %ax
    jz bad_timer
    movw $1, %ax
    outw %ax, %dx
    addw $2, %dx
    xorw %ax, %ax
    outw %ax, %dx
    /* Chain to the actual default IRQ2 handler (rather than our own EOI). */
    pushfw
    lcall *old_irq2
    movb $0x0b, %al
    outb %al, $0x20
    inb $0x20, %al
    testb $4, %al
    jnz bad_master
    movb $0x0a, %al
    outb %al, $0x20
    outb %al, $0xa0
    popw %ds
    popa
    iretw
bad_slave:
    movb $0x25, %al
    jmp fail
bad_master:
    movb $0x26, %al
    jmp fail
bad_timer:
    movb $0x27, %al
    jmp fail
old_irq2: .long 0
pm_base: .word 0
called: .byte 0
.org 510
.word 0xaa55
