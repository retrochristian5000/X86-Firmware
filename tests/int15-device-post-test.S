/* SPDX-License-Identifier: LGPL-3.0-or-later */
/* Boot-sector smoke test: synthetic ISR entry, no disk commands. */
    .code16
    .text
    .globl _start
_start:
    ljmp $0, $start
start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %ss
    movw $0x7c00, %sp

    /* The default handler must not manufacture a disk completion. */
    movb $0, 0x48e
    movw $0x9100, %ax
    stc
    int $0x15
    jc fail
    testb %ah, %ah
    jnz fail
    cmpb $0, 0x48e
    jne fail

    /* Install a guest hook and invoke BIOS ISR entries with IF clear. */
    movw 0x54, %ax
    movw %ax, old15
    movw 0x56, %ax
    movw %ax, old15+2
    movw $hook15, 0x54
    movw $0, 0x56
    movb $0, 0x48e
    andb $0x7f, 0x43e
    int $0x76
    int $0x0e
    cmpb $1, disk_seen
    jne fail
    cmpb $1, floppy_seen
    jne fail
    cmpb $0, bad
    jne fail

    movw old15, %ax
    movw %ax, 0x54
    movw old15+2, %ax
    movw %ax, 0x56
    movb $0x10, %al
    jmp exit
fail:
    movb $0x11, %al
exit:
    movw $0xf4, %dx
    outb %al, %dx
1:  hlt
    jmp 1b

hook15:
    cmpb $0x91, %ah
    jne chain
    pushw %ds
    pushw %ax
    xorw %ax, %ax
    movw %ax, %ds
    popw %ax
    cmpb $0, %al
    je disk
    cmpb $1, %al
    jne unexpected
    testb $0x80, 0x43e
    jz unexpected
    incb floppy_seen
    jmp posted
disk:
    cmpb $0xff, 0x48e
    jne unexpected
    incb disk_seen
    jmp posted
unexpected:
    incb bad
posted:
    popw %ds
    iret
chain:
    ljmp *%cs:old15

old15: .long 0
disk_seen: .byte 0
floppy_seen: .byte 0
bad: .byte 0
    .org 510
    .word 0xaa55
