/* Actual flat COM image, linked at origin 0100h.
 * SPDX-License-Identifier: LGPL-3.0-or-later
 */
.section .text
.code16
.global _start
.macro check service
    pushfw
    popw %ax
    andw $0x0600, %ax
    cmpw $0x0600, %ax
    jne fail_\service
    cld
    movw %cs, %ax
    movw %ds, %dx
    cmpw %ax, %dx
    jne fail_\service
    movw %es, %dx
    cmpw %ax, %dx
    jne fail_\service
    movw %ss, %dx
    cmpw %ax, %dx
    jne fail_\service
    cmpw $0xfffe, %sp
    jne fail_\service
    cmpw $0, %ss:0xfffe
    jne fail_\service
    cmpw $0x5831, %ss:0xf000
    jne fail_\service
    cmpw $0x20cd, 0
    jne fail_\service
.endm
_start:
    movb %dl, drive
    movw $0x5831, %ss:0xf000
    movw $0x0003, %ax
    std
    int $0x10
    check video

    /* ES:BP must refer to the COM program's segment, not physical zero. */
    movw $0x1301, %ax
    movw $0x0007, %bx
    movw $2, %cx
    movw $0x0203, %dx
    movw $message, %bp
    std
    int $0x10
    check video
    movb $3, %ah
    xorb %bh, %bh
    std
    int $0x10
    cmpw $0x0205, %dx
    jne fail_video
    check video

    /* Verify the chars and attribute were read from the nonzero segment. */
    movb $2, %ah
    xorb %bh, %bh
    movw $0x0203, %dx
    std
    int $0x10
    check video
    movb $8, %ah
    xorb %bh, %bh
    std
    int $0x10
    cmpw $0x074f, %ax
    jne fail_video
    check video

    /* DOS-era keyboard caller: store a synthetic key, then read it. */
    movw $0x0500, %ax
    movw $0x1e61, %cx
    std
    int $0x16
    testb %al, %al
    jne fail_keyboard
    check keyboard
    xorw %ax, %ax
    std
    int $0x16
    cmpw $0x1e61, %ax
    jne fail_keyboard
    check keyboard

    std
    int $0x12
    cmpw $512, %ax
    jb fail_clock
    check clock
    xorw %ax, %ax
    std
    int $0x1a
    check clock

    /* Disk-read buffer starts outside the COM image at ES:1000. */
    movw $0x0201, %ax
    movw $5, %cx
    xorb %dh, %dh
    movb drive, %dl
    movw $0x1000, %bx
    std
    int $0x13
    jc fail_disk
    cmpw $0xabcd, 0x1000
    jne fail_disk
    check disk

    /* DOS enumerates possible drives even when no device is installed.
     * A missing second hard disk is type zero, not an I/O error.
     * Both 512-byte block count words must be cleared. */
    movw $0x1500, %ax
    movw $0x1234, %cx
    movw $0xab81, %dx
    std
    int $0x13
    jc fail_disk
    testb %ah, %ah
    jne fail_disk
    orw %dx, %cx
    jne fail_disk
    check disk

    /* Query beyond the two physical floppy slots.  Geometry and pointers
     * must not retain the caller's garbage, and DL is the installed count. */
    movw $0x0800, %ax
    movw $0xab02, %dx
    movw $0x1234, %bx
    movw $0x5678, %cx
    movw $0x9abc, %di
    std
    int $0x13
    jc fail_disk
    orw %bx, %ax
    orw %cx, %ax
    orw %di, %ax
    movw %es, %bx
    orw %bx, %ax
    testw %ax, %ax
    jne fail_disk
    testb %dh, %dh
    jne fail_disk
    cmpb $2, %dl
    ja fail_disk
    /* ES=0 is part of the documented response; restore the COM segment. */
    pushw %cs
    popw %es
    check disk

    movw $0x1500, %ax
    movw $2, %dx
    std
    int $0x13
    jc fail_disk
    testb %ah, %ah
    jne fail_disk
    check disk

    /* E820 writes a response through another nonzero ES:DI pointer. */
    movl $0xe820, %eax
    xorl %ebx, %ebx
    movl $20, %ecx
    movl $0x534d4150, %edx
    movw $0x1200, %di
    movl $0, 0x1210
    std
    int $0x15
    jc fail_memory
    cmpl $0x534d4150, %eax
    jne fail_memory
    cmpl $20, %ecx
    jb fail_memory
    cmpl $0, 0x1210
    je fail_memory
    check memory
    /* The test loader's zero return address leads through PSP INT20. */
    ret

fail_video: movb $'V', %al; jmp fail
fail_keyboard: movb $'K', %al; jmp fail
fail_clock: movb $'T', %al; jmp fail
fail_disk: movb $'D', %al; jmp fail
fail_memory: movb $'M', %al
fail:
    outb %al, $0xe9
    movb $0x11, %al
    outb %al, $0xf4
    cli
    hlt
message: .ascii "OK"
drive: .byte 0
