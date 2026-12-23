/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* BIOS INT13 reset must abort a packet device's pending DRQ without
 * resetting the other drive on the same channel. */
.code16
.text
.globl _start
_start:
    ljmp $0,$start
start:
    cli
    xorw %ax,%ax
    movw %ax,%ds
    movw %ax,%ss
    movw %ax,%es
    movw $0x7c00,%sp
    /* Keep ATA IRQs masked while creating the outstanding packet phase. */
    movw $0x3f6,%dx
    movb $0x0a,%al
    outb %al,%dx
    movw $0x1f6,%dx
    movb $0xa0,%al
    outb %al,%dx
    call delay400
    movw $0x1f2,%dx
    movb $0x5a,%al
    outb %al,%dx
    movw $0x1f6,%dx
    movb $0xb0,%al
    outb %al,%dx
    call delay400
    movw $0x1f7,%dx
    movb $0xa1,%al
    outb %al,%dx
    movw $0xffff,%cx
1:  inb %dx,%al
    andb $0x89,%al
    cmpb $8,%al
    je 2f
    loop 1b
    movb $0x21,%al
    jmp exit
2:  /* CD DL=e0; this used to return success without issuing a reset. */
    xorw %ax,%ax
    movb $0xe0,%dl
    int $0x13
    jc failed_reset
    movw $0x1f7,%dx
    inb %dx,%al
    testb $0x89,%al
    jnz failed_signature
    movw $0x1f4,%dx
    inb %dx,%al
    cmpb $0x14,%al
    jne failed_signature
    incw %dx
    inb %dx,%al
    cmpb $0xeb,%al
    jne failed_signature
    movw $0x1f6,%dx
    inb %dx,%al
    testb $0x10,%al
    jz failed_signature
    movb $0xa0,%al
    outb %al,%dx
    call delay400
    movw $0x1f2,%dx
    inb %dx,%al
    cmpb $0x5a,%al
    jne failed_partner
    /* Verify normal BIOS disk read after the targeted reset. */
    movw $0x0201,%ax
    movw $0x0001,%cx
    movw $0x0080,%dx
    movw $0x600,%bx
    int $0x13
    jc failed_partner
    cmpw $0xaa55,0x7fe
    jne failed_partner
    /* A cooked CD sector remains readable following device reset. */
    movw $dap,%si
    movb $0xe0,%dl
    movb $0x42,%ah
    int $0x13
    jnc read_ok
    /* RESET may leave unit attention for the first request. */
    movw $1,dap+2
    movw $dap,%si
    movb $0xe0,%dl
    movb $0x42,%ah
    int $0x13
    jc failed_read
read_ok:
    cmpw $0x4443,0x1000
    jne failed_read
    movb $0x10,%al
    jmp exit
failed_reset:
    movb $0x22,%al
    jmp exit
failed_signature:
    movb $0x23,%al
    jmp exit
failed_partner:
    movb $0x24,%al
    jmp exit
failed_read:
    movb $0x25,%al
exit:
    movw $0xf4,%dx
    outb %al,%dx
3:  hlt
    jmp 3b
delay400:
    pushw %dx
    movw $0x3f6,%dx
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    inb %dx,%al
    popw %dx
    ret
.balign 4
dap:
    .byte 16,0
    .word 1,0x1000,0
    .quad 0
.org 510
.word 0xaa55
