/* GD5446 DAC state: normal LUT, cursor LUT and hidden DAC isolation.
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
    sti
    cld
    movw $0x005f, %ax
    int $0x10
    movw $0x3c4, %dx
    movw $0x1206, %ax
    outw %ax, %dx
    movw $0x0012, %ax
    outw %ax, %dx

    /* Normal entry 15: blue. Cursor entry 15: magenta. */
    movb $0, %bl
    call write_rgb
    movw $0x3c4, %dx
    movw $0x0212, %ax
    outw %ax, %dx
    movb $0x3f, %bl
    call write_rgb
    movw $0x3c6, %dx
    movb $0x7f, %al
    outb %al, %dx
    call unlock_hdr

    /* Save DAC while cursor LUT selected. */
    movw $0x1c01, %ax
    movw $4, %cx
    movw $0x600, %bx
    int $0x10
    cmpb $0x1c, %al
    jne fail
    cmpb $0x7f, 0x602
    jne fail
    cmpb $0, 0x630
    jne fail
    cmpb $0x3f, 0x632
    jne fail
    call check_cursor_selected

    /* Change the ordinary entry and mask, then leave HDR unlocked. */
    movw $0x3c4, %dx
    movw $0x0012, %ax
    outw %ax, %dx
    movb $0x15, %bl
    call write_rgb
    movw $0x3c4, %dx
    movw $0x0212, %ax
    outw %ax, %dx
    movw $0x3c6, %dx
    movb $0xff, %al
    outb %al, %dx
    call unlock_hdr
    movw $0x1c02, %ax
    movw $4, %cx
    movw $0x600, %bx
    int $0x10
    cmpb $0x1c, %al
    jne fail
    call check_cursor_selected

    /* Normal mask restored, hidden DAC untouched. */
    movw $0x3c8, %dx
    inb %dx, %al
    movw $0x3c6, %dx
    inb %dx, %al
    cmpb $0x7f, %al
    jne fail
    movw $0x3c8, %dx
    inb %dx, %al
    call unlock_hdr
    inb %dx, %al
    testb %al, %al
    jne fail

    /* Cursor remains magenta, normal entry restored to blue. */
    call read_rgb
    cmpb $0x3f, %bl
    jne fail
    movw $0x3c4, %dx
    movw $0x0012, %ax
    outw %ax, %dx
    call read_rgb
    testb %bl, %bl
    jne fail

    /* INT 10h palette services must also address the normal LUT. */
    movw $0x3c4, %dx
    movw $0x0212, %ax
    outw %ax, %dx
    movw $0x1010, %ax
    movw $15, %bx
    movw $0x1234, %cx
    movw $0x1600, %dx
    int $0x10
    call check_cursor_selected
    movw $0x1015, %ax
    movw $15, %bx
    int $0x10
    cmpb $0x12, %ch
    jne fail
    cmpb $0x34, %cl
    jne fail
    cmpb $0x16, %dh
    jne fail
    call check_cursor_selected
    call read_rgb
    cmpb $0x3f, %bl
    jne fail

    /* VBE uses B,G,R,reserved byte order, not port RGB order. */
    movl $0x0027190b, 0x920
    movw $0x4f09, %ax
    xorw %bx, %bx
    movw $1, %cx
    movw $15, %dx
    movw $0x920, %di
    int $0x10
    cmpw $0x004f, %ax
    jne fail
    call check_cursor_selected
    movl $0, 0x920
    movw $0x4f09, %ax
    movw $1, %bx
    movw $1, %cx
    movw $15, %dx
    movw $0x920, %di
    int $0x10
    cmpw $0x004f, %ax
    jne fail
    cmpl $0x0027190b, 0x920
    jne fail
    call check_cursor_selected
    call read_rgb
    cmpb $0x3f, %bl
    jne fail
    movb $0x10, %al
    jmp exit_test

check_cursor_selected:
    movw $0x3c4, %dx
    movb $0x12, %al
    outb %al, %dx
    incw %dx
    inb %dx, %al
    testb $2, %al
    jz fail
    ret

/* BL=red, green=0, blue=63, palette entry 15. */
write_rgb:
    movw $0x3c8, %dx
    movb $15, %al
    outb %al, %dx
    incw %dx
    movb %bl, %al
    outb %al, %dx
    xorb %al, %al
    outb %al, %dx
    movb $0x3f, %al
    outb %al, %dx
    ret

read_rgb:
    movw $0x3c7, %dx
    movb $15, %al
    outb %al, %dx
    addw $2, %dx
    inb %dx, %al
    movb %al, %bl
    inb %dx, %al
    testb %al, %al
    jnz fail
    inb %dx, %al
    cmpb $0x3f, %al
    jne fail
    ret

unlock_hdr:
    movw $0x3c6, %dx
    inb %dx, %al
    inb %dx, %al
    inb %dx, %al
    inb %dx, %al
    ret

fail:
    movb $0x25, %al
exit_test:
    outb %al, $0xf4
    cli
    hlt
.org 510
.word 0xaa55
