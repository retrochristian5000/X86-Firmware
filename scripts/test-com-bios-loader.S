/* Test-only COM caller loader, not a DOS implementation.
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
.section .text
.code16
.global _start
_start:
    ljmp $0, $entry
entry:
    cli
    xorw %ax, %ax
    movw %ax, %ss
    movw $0x7c00, %sp
    movw %ax, %ds
    movb %dl, drive
    cld
    movw $COM_SEG, %ax
    movw %ax, %es
    xorw %di, %di
    xorw %ax, %ax
    movw $128, %cx
    rep stosw
    /* Minimal PSP: return-to-INT20 and empty command tail. */
    movw $0x20cd, %es:0
    movw $0x0d00, %es:0x80
    movw $terminate, 0x80
    movw $0, 0x82
    sti
    /* Read a three-sector COM image immediately above the PSP. */
    movw $0x0203, %ax
    movw $2, %cx
    xorb %dh, %dh
    movb drive, %dl
    movw $0x100, %bx
    int $0x13
    jc loader_fail
    movb drive, %dl        /* Harness parameter for the disk-service test. */
    cli
    movw $COM_SEG, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $0xfffe, %sp
    movw $0, %ss:0xfffe
    sti
    ljmp $COM_SEG, $0x100
terminate:
    /* A near RET from COM must pop zero and execute PSP:0000 INT20.
     * This handler is supplied by the fixture, never installed by BIOS. */
    movw %sp, %bp
    cmpw $2, 0(%bp)
    jne loader_fail
    cmpw $COM_SEG, 2(%bp)
    jne loader_fail
    movb $'P', %al
    jmp done
loader_fail:
    movb $'L', %al
done:
    outb %al, $0xe9
    movb $0x10, %al
    outb %al, $0xf4
    cli
    hlt
drive: .byte 0
.org 510
.word 0xaa55
