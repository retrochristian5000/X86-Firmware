/* SPDX-License-Identifier: LGPL-3.0-or-later */
/*
 * ACPI paths of SeaBIOS checked from a guest booted off an IDE disk:
 *   - RSDP, RSDT, FADT and FACS published to the guest are consistent;
 *   - the FADT PM timer counts;
 *   - S3 resume through FACS (ACPI 6.5, 5.2.10):
 *       1. legacy Firmware_Waking_Vector: real mode, CS:IP = addr>>4:addr&Fh;
 *       2. FACS version >= 1 with X_Firmware_Waking_Vector set: X wins and
 *          is entered with interrupts and paging off and flat 4 GB segments;
 *       3. 64BIT_WAKE_F set although SeaBIOS never sets
 *          64BIT_WAKE_SUPPORTED_F: no 64-bit wake, the legacy vector is used;
 *       4. FACS version 0 with a stray X value: X is reserved, legacy used;
 *   - APM Set Power State off reaches ACPI S5 through PM1a_CNT.
 * QEMU builds a version 0 (ACPI 1.0b) FACS, so steps 2 and 3 write the
 * version byte as an ACPI 2.0+ FACS would carry it.
 *
 * The harness answers each S3 entry with QMP system_wakeup and expects a
 * guest-initiated shutdown.  A failure writes 20h + the check number to
 * isa-debug-exit (port F4h).  Markers go to debugcon (port 402h).
 *
 * Build: as --32 test-acpi-wake.S -o t.o
 *        ld -m elf_i386 -Ttext 0x7c00 --oformat binary t.o -o t.img
 */
.code16
.text
.globl _start
.equ STAGE2_SECTORS, 8
.equ STACK, 0x7000
.equ SEL_CODE32, 0x08
.equ SEL_DATA32, 0x10
.equ SEL_CODE16, 0x18
.equ SEL_DATA16, 0x20
.equ SIG_RSD, 0x20445352            /* "RSD " */
.equ SIG_PTR, 0x20525450            /* "PTR " */
.equ SIG_RSDT, 0x54445352
.equ SIG_FACP, 0x50434146
.equ SIG_FACS, 0x53434146
.equ PM1_S3, 0x2400                 /* SLP_EN | SLP_TYP 1 (QEMU \_S3) */
.equ PM1_SLP_MASK, 0x3c00

_start:
    ljmp $0, $boot
boot:
    cli
    cld
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $STACK, %sp
    sti
    movw $0x0200 + STAGE2_SECTORS, %ax
    movw $0x0002, %cx
    xorb %dh, %dh
    movw $0x7e00, %bx
    int $0x13
    jnc stage2
    movb $1, %al
    jmp fail16
    .org 510
    .word 0xaa55

/* ---------------------------------------------------------------- */
stage2:
    movw $msg_start, %si
    call puts16
    movl $pm_discover, %eax
    call rm_call32
    movw $msg_tables, %si
    call puts16
    movb $1, phase
    movl $pm_arm_phase1, %eax
    call rm_call32
    jmp enter_s3_16

/* Firmware_Waking_Vector target: real mode, any CS:IP for this address. */
    .balign 16
resume16:
    ljmp $0, $resume16_body
resume16_body:
    cli
    cld
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw $STACK, %sp
    movb phase, %al
    cmpb $1, %al
    je 1f
    cmpb $2, %al
    je 2f
    cmpb $3, %al
    je 3f
    cmpb $4, %al
    je 4f
    movb $14, %al
    jmp fail16
1:  movw $msg_legacy, %si
    call puts16
    movb $2, phase
    movl $pm_arm_phase2, %eax
    call rm_call32
    jmp enter_s3_16
2:  movb $7, %al                    /* Version 1 X vector was ignored. */
    jmp fail16
3:  movw $msg_no64, %si
    call puts16
    movb $4, phase
    movl $pm_arm_phase4, %eax
    call rm_call32
    jmp enter_s3_16
4:  movw $msg_v0, %si
    call puts16
    movl $pm_restore_facs, %eax
    call rm_call32
    jmp apm_off

enter_s3_16:
    cli
    movw pm1a_cnt, %dx
    inw %dx, %ax
    andw $~PM1_SLP_MASK, %ax
    orw $PM1_S3, %ax
    outw %ax, %dx
    movl $0x200000, %ecx
1:  addr32 loop 1b
    movb $6, %al                    /* Still running: S3 not entered. */
    jmp fail16

apm_off:
    sti
    movw $0x5300, %ax               /* Installation check. */
    xorw %bx, %bx
    int $0x15
    jc 9f
    cmpw $0x504d, %bx               /* "PM" */
    jne 9f
    movw $0x5301, %ax               /* Connect real-mode interface. */
    xorw %bx, %bx
    int $0x15
    jc 9f
    movw $0x530e, %ax               /* Driver version 1.2. */
    xorw %bx, %bx
    movw $0x0102, %cx
    int $0x15
    jc 9f
    movw $msg_apm, %si
    call puts16
    movw $0x5307, %ax               /* All devices: off. */
    movw $0x0001, %bx
    movw $0x0003, %cx
    int $0x15
    movb $13, %al                   /* Power off returned. */
    jmp fail16
9:  movb $12, %al
    jmp fail16

/* AL = check number. */
fail16:
    addb $0x20, %al
    outb %al, $0xf4
    cli
1:  hlt
    jmp 1b

puts16:
    pushw %ax
    pushw %dx
    movw $0x402, %dx
1:  lodsb
    testb %al, %al
    jz 2f
    outb %al, %dx
    jmp 1b
2:  popw %dx
    popw %ax
    ret

/* Call the flat 32-bit function in EAX with interrupts off; back in real
 * mode with CS=DS=ES=SS=0 afterwards. */
rm_call32:
    pushal
    pushfw
    cli
    movl %eax, call_target
    movw %sp, saved_sp
    lgdtl gdtr
    movl %cr0, %eax
    orb $1, %al
    movl %eax, %cr0
    ljmpl $SEL_CODE32, $1f
.code32
1:  movw $SEL_DATA32, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw %ax, %fs
    movw %ax, %gs
    movzwl saved_sp, %esp
    call *call_target
    ljmpl $SEL_CODE16, $2f
.code16
2:  movw $SEL_DATA16, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw %ax, %fs
    movw %ax, %gs
    movl %cr0, %eax
    andb $0xfe, %al
    movl %eax, %cr0
    ljmpw $0, $3f
3:  xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw %ax, %fs
    movw %ax, %gs
    popfw
    popal
    ret

/* ---------------------------------------------------------------- */
.code32
/* X_Firmware_Waking_Vector target: flat 32-bit from SeaBIOS. */
    .balign 16
resume32:
    /* Interrupts and paging off, protected mode on. */
    pushfl
    popl %eax
    testl $0x200, %eax
    jnz 8f
    movl %cr0, %eax
    testl $1, %eax
    jz 8f
    testl $0x80000000, %eax
    jnz 8f
    /* Every segment register: base 0, 4 GB limit, GDT descriptor. */
    sgdtl gdt_seen
    movw %cs, %ax
    call check_flat
    movw %ds, %ax
    call check_flat
    movw %es, %ax
    call check_flat
    movw %ss, %ax
    call check_flat
    movw %fs, %ax
    call check_flat
    movw %gs, %ax
    call check_flat
    /* Own descriptors and stack from here on. */
    lgdtl gdtr
    ljmpl $SEL_CODE32, $1f
1:  movw $SEL_DATA32, %ax
    movw %ax, %ds
    movw %ax, %es
    movw %ax, %ss
    movw %ax, %fs
    movw %ax, %gs
    movl $STACK, %esp
    movb phase, %al
    cmpb $2, %al
    je 2f
    movb $8, %al                    /* 64-bit request took the X vector. */
    cmpb $3, phase
    je fail32
    movb $9, %al                    /* Version 0 reserved bytes used. */
    cmpb $4, phase
    je fail32
    movb $14, %al
    jmp fail32
2:  movl $msg_xvec, %esi
    call puts32
    movb $3, phase
    call pm_arm_phase3
    movw pm1a_cnt, %dx
    inw %dx, %ax
    andw $~PM1_SLP_MASK, %ax
    orw $PM1_S3, %ax
    outw %ax, %dx
    movl $0x200000, %ecx
3:  loop 3b
    movb $6, %al
    jmp fail32
8:  movb $10, %al
    jmp fail32

/* AX = selector; must name a flat 4 GB GDT descriptor. */
check_flat:
    testw $4, %ax
    jnz 9f
    movzwl %ax, %eax
    andl $~7, %eax
    jz 9f
    movzwl gdt_seen, %edx           /* Limit. */
    cmpl %edx, %eax
    jae 9f
    addl gdt_seen + 2, %eax
    movl (%eax), %edx               /* Limit 15:0, base 15:0. */
    movl 4(%eax), %ecx              /* Base 23:16, limit 19:16, base 31:24. */
    cmpw $0xffff, %dx
    jne 9f
    shrl $16, %edx
    jnz 9f
    testl $0xff0000ff, %ecx         /* Base 31:24 and 23:16. */
    jnz 9f
    movl %ecx, %edx
    andl $0x008f0000, %edx          /* G and limit 19:16. */
    cmpl $0x008f0000, %edx
    jne 9f
    ret
9:  movb $11, %al
    jmp fail32

fail32:
    addb $0x20, %al
    outb %al, $0xf4
    cli
1:  hlt
    jmp 1b

puts32:
    pushl %eax
    pushl %edx
    movw $0x402, %dx
1:  lodsb
    testb %al, %al
    jz 2f
    outb %al, %dx
    jmp 1b
2:  popl %edx
    popl %eax
    ret

/* ESI = table, ECX = length; ZF set when the bytes sum to zero. */
sum_zero:
    pushl %esi
    pushl %ecx
    xorb %al, %al
1:  addb (%esi), %al
    incl %esi
    loop 1b
    testb %al, %al
    popl %ecx
    popl %esi
    ret

/* EDI = SDT, EAX = signature; ZF set when signature, length, sum hold. */
sdt_ok:
    cmpl %eax, (%edi)
    jne 1f
    movl 4(%edi), %ecx
    cmpl $36, %ecx
    jb 1f
    movl %edi, %esi
    call sum_zero
    ret
1:  orl $1, %ecx                    /* Clear ZF. */
    ret

pm_discover:
    movl $0xe0000, %edi
1:  cmpl $SIG_RSD, (%edi)
    jne 2f
    cmpl $SIG_PTR, 4(%edi)
    jne 2f
    movl %edi, %esi
    movl $20, %ecx
    call sum_zero
    jz 3f
2:  addl $16, %edi
    cmpl $0x100000, %edi
    jb 1b
    movb $2, %al                    /* No valid RSDP. */
    jmp fail32
3:  movl 16(%edi), %edi             /* RSDT. */
    movl $SIG_RSDT, %eax
    call sdt_ok
    jnz 9f
    movl 4(%edi), %ecx
    subl $36, %ecx
    shrl $2, %ecx
    leal 36(%edi), %ebx
4:  testl %ecx, %ecx
    jz 9f
    pushl %ecx
    movl (%ebx), %edi
    movl $SIG_FACP, %eax
    call sdt_ok
    popl %ecx
    jz 5f
    addl $4, %ebx
    decl %ecx
    jmp 4b
5:  movl 36(%edi), %eax             /* FIRMWARE_CTRL. */
    movl %eax, facs
    movl 64(%edi), %eax             /* PM1a_CNT_BLK. */
    movw %ax, pm1a_cnt
    movl 76(%edi), %eax             /* PM_TMR_BLK. */
    movw %ax, pm_tmr
    movl facs, %esi
    testl $63, %esi
    jnz 8f
    testl %esi, %esi
    jz 8f
    cmpl $SIG_FACS, (%esi)
    jne 8f
    cmpl $64, 4(%esi)
    jb 8f
    movl 24(%esi), %eax             /* Keep QEMU's X value and version. */
    movl %eax, orig_x
    movb 32(%esi), %al
    movb %al, orig_version
    cmpw $0, pm1a_cnt
    je 9f
    /* PM timer: must advance (24-bit counter at 3.58 MHz). */
    movw pm_tmr, %dx
    testw %dx, %dx
    jz 7f
    inl %dx, %eax
    andl $0xffffff, %eax
    movl %eax, %ebx
    movl $0x100000, %ecx
6:  inl %dx, %eax
    andl $0xffffff, %eax
    cmpl %eax, %ebx
    jne 1f
    loop 6b
7:  movb $5, %al
    jmp fail32
1:  movl $msg_pmtmr, %esi
    call puts32
    ret
8:  movb $4, %al
    jmp fail32
9:  movb $3, %al
    jmp fail32

/* EAX = legacy vector, EDX = X vector, BL = version, BH = OSPM flags. */
set_facs:
    movl facs, %edi
    movl %eax, 12(%edi)
    movl %edx, 24(%edi)
    movl $0, 28(%edi)
    movb %bl, 32(%edi)
    movzbl %bh, %eax
    movl %eax, 36(%edi)
    wbinvd
    ret

pm_arm_phase1:
    movl $resume16, %eax
    xorl %edx, %edx
    movb orig_version, %bl
    movb $0, %bh
    jmp set_facs
pm_arm_phase2:
    movl $resume16, %eax
    movl $resume32, %edx
    movw $0x0001, %bx               /* Version 1, OSPM flags 0. */
    jmp set_facs
pm_arm_phase3:
    movl $resume16, %eax
    movl $resume32, %edx
    movw $0x0101, %bx               /* Version 1, 64BIT_WAKE_F. */
    jmp set_facs
pm_arm_phase4:
    movl $resume16, %eax
    movl $resume32, %edx            /* Reserved bytes in a v0 FACS. */
    movw $0x0000, %bx
    jmp set_facs
pm_restore_facs:
    xorl %eax, %eax
    movl orig_x, %edx
    movb orig_version, %bl
    movb $0, %bh
    jmp set_facs

/* ---------------------------------------------------------------- */
    .balign 8
gdt:
    .quad 0
    .quad 0x00cf9a000000ffff        /* 08h: flat 32-bit code */
    .quad 0x00cf92000000ffff        /* 10h: flat 32-bit data */
    .quad 0x00009a000000ffff        /* 18h: 16-bit code, base 0 */
    .quad 0x000092000000ffff        /* 20h: 16-bit data, base 0 */
gdt_end:
gdtr:
    .word gdt_end - gdt - 1
    .long gdt
gdt_seen:
    .word 0
    .long 0
call_target: .long 0
saved_sp:    .word 0
facs:        .long 0
orig_x:      .long 0
pm1a_cnt:    .word 0
pm_tmr:      .word 0
orig_version: .byte 0
phase:       .byte 0

msg_start:  .asciz "ACPITEST: stage 2\n"
msg_tables: .asciz "ACPITEST: tables\n"
msg_pmtmr:  .asciz "ACPITEST: pm timer\n"
msg_legacy: .asciz "ACPITEST: legacy resume\n"
msg_xvec:   .asciz "ACPITEST: x vector resume\n"
msg_no64:   .asciz "ACPITEST: 64-bit request used legacy vector\n"
msg_v0:     .asciz "ACPITEST: version 0 ignored x vector\n"
msg_apm:    .asciz "ACPITEST: apm power off\n"

    .org 512 * (1 + STAGE2_SECTORS)
