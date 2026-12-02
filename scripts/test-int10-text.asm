; SPDX-License-Identifier: GPL-2.0-or-later
; Verify legacy video services through the installed INT 10h handler.
bits 16
org 0x7c00

start:
    cli
    xor ax, ax
    mov ds, ax
    mov es, ax
    mov ss, ax
    mov sp, 0x7c00
    sti
    cld

    ; Mode 03h and mode query.
    mov byte [stage], 'M'
    mov ax, 0x0003
    int 0x10
    mov ax, 0x0fff
    mov bx, 0xff00
    int 0x10
    cmp ax, 0x5003
    jne fail
    cmp bh, 0
    jne fail

    ; Set and query cursor position.
    mov byte [stage], 'C'
    mov ax, 0x0200
    xor bx, bx
    mov dx, 0x0102
    int 0x10
    mov ax, 0x0300
    xor bx, bx
    int 0x10
    cmp dx, 0x0102
    jne fail

    ; Write character and attribute, then read it through BIOS and VRAM.
    mov byte [stage], 'W'
    mov ax, 0x0941
    mov bx, 0x001e
    mov cx, 1
    int 0x10
    mov ax, 0x0800
    xor bx, bx
    int 0x10
    cmp ax, 0x1e41
    jne fail
    mov ax, 0xb800
    mov es, ax
    cmp word [es:164], 0x1e41
    jne fail

    ; Teletype preserves text attribute and advances the cursor.
    mov byte [stage], 'T'
    mov ax, 0x0e42
    mov bx, 0x0007
    int 0x10
    cmp word [es:164], 0x1e42
    jne fail
    mov ax, 0x0300
    xor bx, bx
    int 0x10
    cmp dx, 0x0103
    jne fail

    ; Character-only write preserves the attribute.
    mov byte [stage], 'A'
    mov ax, 0x0200
    xor bx, bx
    mov dx, 0x0102
    int 0x10
    mov ax, 0x0a43
    xor bx, bx
    mov cx, 1
    int 0x10
    cmp word [es:164], 0x1e43
    jne fail

    ; Clear a one-cell window with a new attribute.
    mov byte [stage], 'S'
    mov ax, 0x0600
    mov bx, 0x0700
    mov cx, 0x0102
    mov dx, cx
    int 0x10
    cmp word [es:164], 0x0720
    jne fail

    ; Compare the loaded plane-2 glyph with its ROM font source.
    mov byte [stage], 'G'
    mov ax, 0x1130
    mov bx, 0x0600
    int 0x10
    cmp cx, 16
    jne fail
    push ds
    push es
    pop ds
    mov si, bp
    add si, 65 * 16
    mov ax, 0xa000
    mov es, ax
    mov di, 65 * 32
    mov dx, 0x3c4
    mov ax, 0x0704
    out dx, ax
    mov dx, 0x3ce
    mov ax, 0x0204
    out dx, ax
    mov ax, 0x0005
    out dx, ax
    mov ax, 0x0406
    out dx, ax
    mov cx, 16
    cld
    repe cmpsb
    pop ds
    jne fail
    mov ax, 0x0003
    int 0x10

    mov al, 'P'
    jmp finish
fail:
    mov al, [stage]
finish:
    out 0xe9, al
    mov dx, 0xf4
    mov al, 0x10
    out dx, al
    cli
    hlt
stage: db 0
times 510-($-$$) db 0
dw 0xaa55
