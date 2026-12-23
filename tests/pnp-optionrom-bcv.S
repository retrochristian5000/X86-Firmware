/* SPDX-License-Identifier: GPL-2.0-or-later */
/* Synthetic ISA PnP/DDIM expansion ROM. INIT modifies resident data;
 * the expansion-header checksum remains valid. BCV must receive IPL AX=4. */
.code16
.text
.global _start
_start:
    .word 0xaa55
    .byte 1
    jmp init
    .org 0x1a
    .word pnp - _start
    .org 0x20
pnp:
    .ascii "$PnP"
    .byte 1,2
    .word 0
    .byte 0,0
    .long 0
    .word 0,0
    .byte 1,1,0,0x84
    .word bcv - _start,0,0,0,0
init:
    movb $0x5a,%cs:marker
    movw $4,%ax
    lret
bcv:
    cmpw $4,%ax
    jne bad
    cmpb $0x5a,%cs:marker
    jne bad
    movb $0x10,%al
    jmp done
bad:
    movb $0x21,%al
done:
    outb %al,$0xf4
    cli
    hlt
marker: .byte 0
.org 511
.byte 0
