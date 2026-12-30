/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* LILO's EDD metadata sequence on both ATA and native SATA disks. */
.section .text
.code16
.global _start
_start:
    ljmp $0, $start
start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $0x7c00, %sp
    sti
    movb %dl, drive
    movw $0x55aa, %bx
    movw $0x4100, %ax
    int $0x13
    jc fail
    cmpw $0xaa55, %bx
    jne fail
    testw $1, %cx
    jz fail
    /* A 30-byte LILO record may contain bytes left by another drive. */
    movw $30, params
    movl $0xdeadbeef, params+26
    call get_params
    cmpw $30, params
    jne fail
    cmpl $32768, params+16
    jne fail
    cmpl $0, params+20
    jne fail
    cmpw $512, params+24
    jne fail
.if EXPECT_DPTE
    cmpl $0xffffffff, params+26
    je fail
    cmpl $0, params+26
    je fail
    cmpl $0xdeadbeef, params+26
    je fail
.else
    cmpl $0xffffffff, params+26
    jne fail
.endif
    /* EDD1 callers only own 26 bytes. Do not touch bytes after that. */
    movw $26, params
    movl $0xdeadbeef, params+26
    call get_params
    cmpw $26, params
    jne fail
    cmpl $0xdeadbeef, params+26
    jne fail
.if EXPECT_DPTE
    /* A larger caller buffer still selects the T13 44-byte device path. */
    movw $80, params
    call get_params
    cmpw $30, params
    jne fail
    cmpw $0xbedd, params+30
    jne fail
    cmpb $44, params+32
    jne fail
    xorw %ax, %ax
    movw $44, %cx
    movw $params+30, %si
    cld
sum:
    addb (%si), %al
    incw %si
    loop sum
    testb %al, %al
    jne fail
.endif
    /* The same advertised drive must perform real LBA packet reads. */
    movw $0x4200, %ax
    movb drive, %dl
    movw $dap, %si
    int $0x13
    jc fail
    cmpw $0x1234, 0x8000
    jne fail
    movb $0x10, %al
    jmp exit
get_params:
    movw $0x4800, %ax
    movb drive, %dl
    movw $params, %si
    int $0x13
    jc fail
    testb %ah, %ah
    jne fail
    ret
fail:
    movb $0x20, %al
exit:
    outb %al, $0xf4
    cli
1:  hlt
    jmp 1b
drive: .byte 0
.balign 4
dap:
    .byte 16, 0
    .word 1
    .word 0x8000, 0
    .quad 1
params: .space 80
.org 510
.word 0xaa55
