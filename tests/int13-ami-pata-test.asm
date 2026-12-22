; SPDX-License-Identifier: LGPL-3.0-or-later
; Two PATA disks on primary master/slave, plus a secondary master.
bits 16
org 0x7c00
    jmp 0:start
start:
    cli
    xor ax, ax
    mov ds, ax
    mov ss, ax
    mov sp, 0x7c00
    sti
    ; The checks outgrew one sector: load sectors 2-3 behind the boot sector.
    mov es, ax
    mov bx, 0x7e00
    mov ax, 0x0202
    mov cx, 2
    xor dh, dh
    mov dl, 0x80
    int 0x13
    jc load_failed
    jmp main
load_failed:
    mov al, 0x12
    out 0xf4, al
    cli
    hlt
times 510-($-$$) db 0
dw 0xaa55

main:
    mov dl, 0x80
    mov si, params
    call query
    les di, [params+26]
    mov [first], di
    mov [first+2], es
    cmp word [es:di], 0x1f0
    jne fail
    cmp word [es:di+2], 0x3f6
    jne fail
    cmp byte [es:di+4], 0xe0
    jne fail
    cmp byte [es:di+6], 14
    jne fail
    cmp byte [es:di+5], 0
    jne fail
    call sum

    mov dl, 0x81
    mov si, params
    call query
    les di, [params+26]
    cmp byte [es:di+4], 0xf0
    jne fail
    cmp word [es:di], 0x1f0
    jne fail
    call sum
    les di, [first]
    cmp byte [es:di+4], 0xe0
    jne fail
    call sum

    mov dl, 0x82
    mov si, params
    call query
    les di, [params+26]
    cmp word [es:di], 0x170
    jne fail
    cmp word [es:di+2], 0x376
    jne fail
    cmp byte [es:di+6], 15
    jne fail
    call sum
    les di, [first]
    cmp word [es:di], 0x1f0
    jne fail
    cmp byte [es:di+4], 0xe0
    jne fail

    mov ax, 0x0800
    mov dl, 0x80
    int 0x13
    jc fail
    mov ax, es
    cmp ax, [0x41*4+2]
    jne fail
    cmp di, [0x41*4]
    jne fail
    mov ax, 0x0800
    mov dl, 0x81
    int 0x13
    jc fail
    mov ax, es
    cmp ax, [0x46*4+2]
    jne fail
    cmp di, [0x46*4]
    jne fail

    mov ax, 0x4800
    mov dl, 0x83
    mov si, params
    mov word [si], 30
    int 0x13
    jnc fail
    ; Secondary slave ATAPI CD-ROM (no medium required).
    mov dl, 0xe0
    mov si, params
    mov word [si], 66
    mov ax, 0x4800
    int 0x13
    jc fail
    cmp word [si+30], 0xbedd
    jne fail
    cmp byte [si+32], 36
    jne fail
    cmp dword [si+40], 'ATAP'
    jne fail
    cmp dword [si+44], 'I   '
    jne fail
    cmp byte [si+56], 1
    jne fail
    cmp byte [si+57], 0
    jne fail
    les di, [si+26]
    cmp word [es:di], 0x170
    jne fail
    cmp word [es:di+2], 0x376
    jne fail
    cmp byte [es:di+4], 0xb0
    jne fail
    mov ax, [es:di+10]
    and ax, 0x70
    cmp ax, 0x60
    jne fail
    call sum
    ; Verify both variants' checksums over their device-path extension.
    mov di, si
    add di, 30
    mov cx, 36
    call path_sum
    mov word [si], 74
    mov ax, 0x4800
    mov dl, 0xe0
    int 0x13
    jc fail
    cmp byte [si+32], 44
    jne fail
    cmp dword [si+40], 'ATAP'
    jne fail
    cmp dword [si+44], 'I   '
    jne fail
    cmp byte [si+56], 1
    jne fail
    mov di, si
    add di, 30
    mov cx, 44
    call path_sum
    mov al, 0x10
    jmp exit
path_sum:
    xor al, al
.next:
    add al, [di]
    inc di
    loop .next
    test al, al
    jnz fail
    ret
query:
    mov word [si], 30
    mov ax, 0x4800
    int 0x13
    jc fail
    cmp word [si], 30
    jne fail
    cmp dword [si+26], 0xffffffff
    je fail
    ret
sum:
    push di
    mov cx, 16
    xor al, al
.next:
    add al, [es:di]
    inc di
    loop .next
    pop di
    test al, al
    jnz fail
    ret
fail:
    mov al, 0x11
exit:
    mov dx, 0xf4
    out dx, al
    cli
.halt:
    hlt
    jmp .halt
first: dd 0
params: times 74 db 0
times 1536-($-$$) db 0
