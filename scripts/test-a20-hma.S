/* SPDX-License-Identifier: GPL-2.0-or-later */
/* DOS-style A20 and HMA alias probe; no guest OS required. */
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
    movw $0xffff, %ax
    movw %ax, %es
    sti

    movw $0x2401, %ax
    int $0x15
    jc fail
    movw $0x2402, %ax
    int $0x15
    jc fail
    cmpw $1, %ax
    jne fail
    movw $0x1234, 0x7000
    movw $0xabcd, %es:0x7010
    cmpw $0x1234, 0x7000
    jne fail

    movw $0x2400, %ax
    int $0x15
    jc fail
    movw $0x2402, %ax
    int $0x15
    jc fail
    testw %ax, %ax
    jnz fail
    cmpw $0x1234, %es:0x7010
    jne fail
    movw $0x5678, %es:0x7010
    cmpw $0x5678, 0x7000
    jne fail

    movw $0x2401, %ax
    int $0x15
    jc fail
    movw $0x2402, %ax
    int $0x15
    jc fail
    cmpw $1, %ax
    jne fail
    cmpw $0xabcd, %es:0x7010
    jne fail
    cmpw $0x5678, 0x7000
    jne fail

    /* Fast latch low, keyboard latch high: BIOS must report actual A20. */
    movb $0xdf, %al
    outb %al, $0x64
    inb $0x92, %al
    andb $0xfc, %al
    outb %al, $0x92
    movw $0x2402, %ax
    int $0x15
    jc fail
    cmpw $1, %ax
    jne fail
    movw $0x2400, %ax
    int $0x15
    jc fail
    call check_a20_off
    cmpw $0x5678, %es:0x7010
    jne fail
    /* Fill a 64 KiB source with distinct words. */
    movw $0x2000, %ax
    movw %ax, %es
    xorw %di, %di
    movw $0x8000, %cx
    movw $0x1234, %ax
fill:
    stosw
    incw %ax
    loop fill

    movw $0x2400, %ax
    int $0x15
    jc fail
    xorw %ax, %ax
    movw %ax, %es
    movw $gdt, %si
    movw $0x8001, %cx
    movw $0x8700, %ax
    int $0x15
    jnc fail
    cmpb $2, %ah
    jne fail
    call check_a20_off

    /* A short source limit and a read-only destination must fail safely. */
    movw $0, gdt+16
    call reject_move
    movw $0xffff, gdt+16
    movb $0x91, gdt+29
    call reject_move
    movb $0x93, gdt+29

    /* Detect accidental writes to the A20-masked alias. */
    movw $0x1000, %ax
    movw %ax, %es
    movw $0xdead, %es:0

    /* Copy the maximum legal count above 1 MiB, then back. */
    movw $0x8000, %cx
    call copy_block
    movw $0x1000, %ax
    movw %ax, %es
    cmpw $0xdead, %es:0
    jne fail
    movb $0x11, gdt+20
    movb $0x03, gdt+28
    movw $0x8000, %cx
    call copy_block
    movw $0x3000, %ax
    movw %ax, %es
    xorw %di, %di
    movw $0x8000, %cx
    movw $0x1234, %ax
verify:
    scasw
    jne fail
    incw %ax
    loop verify

    /* Exercise the odd-word copy path. */
    movw $0, %es:0
    movw $1, %cx
    call copy_block
    movw $0x3000, %ax
    movw %ax, %es
    cmpw $0x1234, %es:0
    jne fail
    movb $0x10, %al
    jmp finish
fail:
    movb $0x11, %al
finish:
    movw $0xf4, %dx
    outb %al, %dx
    cli
    hlt

reject_move:
    xorw %ax, %ax
    movw %ax, %es
    movw $gdt, %si
    movw $1, %cx
    movw $0x8700, %ax
    int $0x15
    jnc fail
    cmpb $2, %ah
    jne fail
    jmp check_a20_off

copy_block:
    xorw %ax, %ax
    movw %ax, %es
    movw $gdt, %si
    movw $0x8700, %ax
    int $0x15
    jc fail
    testb %ah, %ah
    jnz fail
check_a20_off:
    movw $0x2402, %ax
    int $0x15
    jc fail
    testw %ax, %ax
    jnz fail
    ret

.align 8
gdt:
    .quad 0, 0
    .quad 0x000093020000ffff, 0x000093110000ffff
    .quad 0, 0
.org 510
.word 0xaa55
