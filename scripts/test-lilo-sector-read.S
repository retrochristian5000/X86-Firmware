/* SPDX-License-Identifier: LGPL-3.0-or-later */
.section .text
.code16
.global _start
_start:
    ljmp $0, $load_probe
load_probe:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $0x7c00, %sp
    sti
    pushw %dx
    movw $0x7e00, %bx
    movw $0x0202, %ax
    movw $2, %cx
    xorb %dh, %dh
    int $0x13
    popw %dx
    jc boot_fail
    ljmp $0, $start
boot_fail:
    movb $0x21, %al
    outb %al, $0xf4
    cli
    hlt
.org 440
.long 0
.org 510
.word 0xaa55
start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %ss
    movw $0x7c00, %sp
    sti
    cmpb $0x80, %dl
    jne fail
    movb %dl, drive
    cmpl $expected_boot_id, 0x7db8
    jne fail
    movw $0x0800, %ax
    int $0x13
    jc fail
    cmpb $2, %dl
    jne fail
    .if CHECK_LAST
    /* LILO's linear fallback trusts the maximum cylinder from AH=08h. */
    cmpb $expected_last_cylinder, %ch
    jne fail
    .endif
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

    /* LILO 22.5-style volume identification. */
    movb $0x80, %dl
    movl $expected_boot_id, %eax
    movl $expected_boot_sectors, %ecx
    call check_volume
    movb $0x81, %dl
    movl $other_id, %eax
    movl $other_sectors, %ecx
    call check_volume

.if !CHECK_LAST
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

.else
    /* Last two sectors of the exact host-supplied geometry. */
    movw $expected_last_cx, chs_cx
    movb $15, chs_head
    movl $expected_last_lba, dap_lba
    movw $0xcafe, expected
    call compare_reads
.endif

    movb $0x10, %al
    jmp exit
check_volume:
    movb %dl, scan_drive
    movl %eax, scan_id
    movl %ecx, scan_capacity
    xorw %ax, %ax
    movw %ax, %es
    movw $0x9000, %bx
    movw $0x0201, %ax
    movw $1, %cx
    xorb %dh, %dh
    int $0x13
    jc fail
    movl scan_id, %eax
    cmpl %eax, 0x91b8
    jne fail
    movw $1, dap_count
    movl $0, dap_lba
    movw $dap, %si
    movw $0x4200, %ax
    movb scan_drive, %dl
    int $0x13
    jc fail
    cmpw $1, dap_count
    jne fail
    movl scan_id, %eax
    cmpl %eax, 0x95b8
    jne fail
    movw $26, edd
    movw $edd, %si
    movw $0x4800, %ax
    movb scan_drive, %dl
    int $0x13
    jc fail
    cmpw $26, edd
    jne fail
    movl scan_capacity, %eax
    cmpl %eax, edd+16
    jne fail
    cmpl $0, edd+20
    jne fail
    cmpw $512, edd+24
    jne fail
    ret

compare_reads:
    xorw %ax, %ax
    movw %ax, %es
    cld
    movw $0x9000, %di
    movw $1024, %cx
    rep stosw
    movw $0x0202, %ax
    movw $0x9000, %bx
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
    movw $0x9000, %si
    movw $0x9400, %di
    movw $512, %cx
    repe cmpsw
    jne fail
    /* Independent expected contents, not just agreement between reads. */
    movw expected, %ax
    movw $0x9000, %di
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
    .word 0x9400, 0
dap_lba: .quad 0
scan_drive: .byte 0
scan_id: .long 0
scan_capacity: .long 0
.balign 4
edd: .space 26
.org 1536
