/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* In SFNM, primary ATA IRQ14 can nest within secondary ATAPI IRQ15.
 * Completing IRQ14 must not release the master's cascade while IRQ15
 * is in service. Exercise the installed BIOS or IDE option-ROM ISR. */
.code16
.text
.global _start
_start:
    ljmp $0,$start
start:
    cli
    xorw %ax,%ax
    movw %ax,%ds
    movw %ax,%ss
    movw $0x7c00,%sp
    movw $irq15,0x1dc
    movw $0,0x1de
    /* ICW4: master special fully nested mode; slave standard 8086. */
    movb $0x11,%al
    outb %al,$0x20
    outb %al,$0xa0
    movb $0x08,%al
    outb %al,$0x21
    movb $0x70,%al
    outb %al,$0xa1
    movb $0x04,%al
    outb %al,$0x21
    movb $0x02,%al
    outb %al,$0xa1
    movb $0x11,%al
    outb %al,$0x21
    movb $1,%al
    outb %al,$0xa1
    movb $0xfb,%al
    outb %al,$0x21
    movb $0x3f,%al
    outb %al,$0xa1
    movb $0,0x48e
    movw $0x176,%dx
    movb $0xa0,%al
    outb %al,%dx
    movw $0x177,%dx
    inb %dx,%al
    movw $0x376,%dx
    movb $8,%al
    outb %al,%dx
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    movw $0x177,%dx
    movb $0xa1,%al
    outb %al,%dx
    sti
    hlt
    cli
    movb $0x21,%al
    jmp finish
irq15:
    call check_cascade
    /* Issue IDENTIFY to the primary disk while secondary IRQ15 is
     * still in service. The BIOS's INT 76h will run as nested IRQ14. */
    movw $0x1f6,%dx
    movb $0xa0,%al
    outb %al,%dx
    movw $0x1f7,%dx
    inb %dx,%al
    movw $0x3f6,%dx
    movb $8,%al
    outb %al,%dx
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    movw $0x1f7,%dx
    movb $0xec,%al
    outb %al,%dx
    sti
    hlt
    cli
    cmpb $0xff,0x48e
    jne bad_completion
    call check_cascade
    movw $0x1f7,%dx
    call read_status
    movw $0x1f0,%dx
    movw $256,%cx
1:  inw %dx,%ax
    loop 1b
    movw $0x177,%dx
    call read_status
    movw $0x170,%dx
    movw $256,%cx
2:  inw %dx,%ax
    loop 2b
    movb $0x67,%al
    outb %al,$0xa0
    movb $0x62,%al
    outb %al,$0x20
    movb $0x0b,%al
    outb %al,$0xa0
    inb $0xa0,%al
    testb %al,%al
    jnz bad_slave
    movb $0x0b,%al
    outb %al,$0x20
    inb $0x20,%al
    testb $4,%al
    jnz bad_master
    movb $0x10,%al
    jmp finish
check_cascade:
    movb $0x0b,%al
    outb %al,$0xa0
    inb $0xa0,%al
    cmpb $0x80,%al
    jne bad_slave
    movb $0x0b,%al
    outb %al,$0x20
    inb $0x20,%al
    testb $4,%al
    jz bad_master
    ret
read_status:
    inb %dx,%al
    andb $0x89,%al
    cmpb $8,%al
    jne bad_data
    ret
bad_completion:
    movb $0x22,%al
    jmp finish
bad_slave:
    movb $0x23,%al
    jmp finish
bad_master:
    movb $0x24,%al
    jmp finish
bad_data:
    movb $0x25,%al
finish:
    outb %al,$0xf4
    cli
    hlt
.org 510
.word 0xaa55
