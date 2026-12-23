/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* Real secondary ATA IRQ15. DOS-style chaining to BIOS INT 76h / 0Eh
 * must not acknowledge our ATAPI interrupt or the master cascade.
 */
    .code16
    .text
    .globl _start
_start:
    ljmp $0, $start
start:
    cli
    xorw %ax,%ax
    movw %ax,%ds
    movw %ax,%ss
    movw $0x7c00,%sp
    /* Hook IRQ15 and mask all other sources. */
    movw $irq15,0x1dc
    movw $0,0x1de
    movb $0xfb,%al
    outb %al,$0x21
    movb $0x7f,%al
    outb %al,$0xa1
    /* Secondary master: drain any old IRQ and allow device interrupts. */
    movw $0x176,%dx
    movb $0xa0,%al
    outb %al,%dx
    movw $0x376,%dx
    movb $8,%al
    outb %al,%dx
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    movw $0x177,%dx
    movw $0xffff,%cx
wait_ready:
    inb %dx,%al
    testb $0x80,%al
    jz issue
    loop wait_ready
    movb $0x12,%al
    jmp exit
issue:
    movb $0xa1,%al /* IDENTIFY PACKET DEVICE */
    outb %al,%dx
    sti
    hlt
    cli
    movb $0x13,%al /* unexpected return */
    jmp exit

irq15:
    cli
    /* Confirm genuine IRQ15 and master IR2 are both in-service. */
    movb $0x0b,%al
    outb %al,$0xa0
    inb $0xa0,%al
    testb $0x80,%al
    jz bad_irq
    movb $0x0b,%al
    outb %al,$0x20
    inb $0x20,%al
    testb $4,%al
    jz bad_irq
    /* Invoke BIOS disk completion callbacks as a DOS hook might. */
    int $0x76
    int $0x0e
    movb $0x0b,%al
    outb %al,$0xa0
    inb $0xa0,%al
    testb $0x80,%al
    jz lost_slave
    movb $0x0b,%al
    outb %al,$0x20
    inb $0x20,%al
    testb $4,%al
    jz lost_master
    /* Read the actual device status and its 512-byte IDENTIFY packet. */
    movw $0x177,%dx
    inb %dx,%al
    andb $0x89,%al
    cmpb $8,%al
    jne bad_data
    movw $0x170,%dx
    movw $256,%cx
    inw %dx,%ax
    testw $0x8000,%ax
    jz bad_data
    decw %cx
1:  inw %dx,%ax
    loop 1b
    movb $0x67,%al
    outb %al,$0xa0
    movb $0x62,%al
    outb %al,$0x20
    movb $0x10,%al
    jmp exit
bad_irq:
    movb $0x14,%al
    jmp exit
lost_slave:
    movb $0x15,%al
    jmp exit
lost_master:
    movb $0x16,%al
    jmp exit
bad_data:
    movb $0x17,%al
exit:
    movw $0xf4,%dx
    outb %al,%dx
2:  hlt
    jmp 2b
    .org 510
    .word 0xaa55
