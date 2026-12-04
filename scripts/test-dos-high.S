/* SPDX-License-Identifier: GPL-2.0-or-later */
/* DOS=HIGH-style conventional entry stub and real-mode HMA routine. */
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
    cld
    sti
.ifdef EXPECT_BOOT_A20_OFF
    movw $0x2402, %ax
    int $0x15
    jc fail
    testw %ax, %ax
    jnz fail
.endif

    /* Install different routines at the same offset with A20 on/off. */
    movw $0x2401, %ax
    int $0x15
    jc fail
    xorw %ax, %ax
    movw %ax, %es
    movw $low_code, %si
    movw $0x7000, %di
    movw $(low_end-low_code), %cx
    rep movsb
    movw $0xffff, %ax
    movw %ax, %es
    movw $hma_code, %si
    movw $0x7010, %di
    movw $(hma_end-hma_code), %cx
    rep movsb

    movw $16, %bp
again:
    movw $0x2401, %ax
    int $0x15
    jc fail
    lcall $0xffff, $0x7010
    cmpw $0xabcd, %ax
    jne fail

    movw $0x2400, %ax
    int $0x15
    jc fail
    lcall $0xffff, $0x7010
    cmpw $0x1234, %ax
    jne fail
    decw %bp
    jnz again
    movb $0x10, %al
    jmp finish
fail:
    movb $0x11, %al
finish:
    movw $0xf4, %dx
    outb %al, %dx
    cli
    hlt
    jmp finish

low_code:
    movw $0x1234, %ax
    lret
low_end:

hma_code:
    /* Return from ordinary BIOS interrupts into the HMA, not its alias. */
    pushw %bp
    pushw %es
    movw $0x8800, %ax
    int $0x15
    jc hma_fail
    testw %ax, %ax
    jz hma_fail

    /* Disk I/O uses conventional RAM, as required by XMS. */
    xorw %ax, %ax
    movw %ax, %es
    movw $0x6000, %bx
    movw $0x0201, %ax
    movw $1, %cx
    xorw %dx, %dx
    int $0x13
    jc hma_fail
    cmpw $0xaa55, %es:0x61fe
    jne hma_fail

    movw $0x2402, %ax
    int $0x15
    jc hma_fail
    cmpw $1, %ax
    jne hma_fail
    movw $0xabcd, %ax
    jmp hma_return
hma_fail:
    xorw %ax, %ax
hma_return:
    popw %es
    popw %bp
    lret
hma_end:
.org 510
.word 0xaa55
