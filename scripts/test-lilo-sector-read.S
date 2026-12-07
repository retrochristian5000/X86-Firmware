/* SPDX-License-Identifier: LGPL-3.0-or-later */
.section .text
.code16
.global _start
_start:
    ljmp $0, $start
start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %ss
    movw $0x7c00, %sp
    sti
    movb %dl, drive
    movw $0x0800, %ax
    int $0x13
    jc fail
    andb $63, %cl
    cmpb $63, %cl
    jne fail
    cmpb $15, %dh
    jne fail
    movw $0x55aa, %bx
    movw $0x4100, %ax
    movb drive, %dl
    int $0x13
    jc fail
    cmpw $0xaa55, %bx
    jne fail
    testw $1, %cx
    jz fail

    /* Track boundary: LBA 62 then 63. */
    movw $0x003f, chs_cx
    movb $0, chs_head
    movl $62, dap_lba
    movw $0xa162, expected
    call compare_reads

    /* Cylinder boundary: LBA 1007 then 1008. */
    movw $0x003f, chs_cx
    movb $15, chs_head
    movl $1007, dap_lba
    movw $0xb107, expected
    call compare_reads

    movb $0x10, %al
    jmp exit
compare_reads:
    xorw %ax, %ax
    movw %ax, %es
    cld
    movw $0x8000, %di
    movw $1024, %cx
    rep stosw
    movw $0x0202, %ax
    movw $0x8000, %bx
    movw chs_cx, %cx
    movb chs_head, %dh
    movb drive, %dl
    int $0x13
    jc fail
    movw $2, dap_count
    movw $dap, %si
    movw $0x4200, %ax
    movb drive, %dl
    int $0x13
    jc fail
    cmpw $2, dap_count
    jne fail
    xorw %ax, %ax
    movw %ax, %es
    cld
    movw $0x8000, %si
    movw $0x8400, %di
    movw $512, %cx
    repe cmpsw
    jne fail
    /* Independent expected contents, not just agreement between reads. */
    movw expected, %ax
    movw $0x8000, %di
    movw $256, %cx
    repe scasw
    jne fail
    incw %ax
    movw $256, %cx
    repe scasw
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
chs_head: .byte 0
chs_cx: .word 0
expected: .word 0
.balign 4
dap:
    .byte 16, 0
dap_count: .word 2
    .word 0x8400, 0
dap_lba: .quad 0
.org 510
.word 0xaa55
