#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual SeaBIOS ring operations using a mocked BDA."""
from pathlib import Path
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
kbd = (root / "src/kbd.c").read_text()
ring = kbd[kbd.index("#define KBD_BUF_START"):kbd.index("static int\nkbd_command")]
ctrl = kbd[kbd.index("static void\nkbd_ctrl_break"):kbd.index("static void\nkbd_sysreq")]
stub = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
struct bios_data_area_s {
    u8 prefix[0x1a];
    u16 kbd_buf_head, kbd_buf_tail;
    u8 kbd_buf[32];
    u8 pad[0x80 - 0x3e];
    u16 kbd_buf_start_offset, kbd_buf_end_offset;
    u8 pad2[0x96 - 0x84], kbd_flag1, break_flag;
    u8 rest[0x100 - 0x98];
};
static union {
    struct bios_data_area_s bda;
    u16 words[32768];
} memory;
#define GET_BDA(field) (memory.bda.field)
#define SET_BDA(field, val) (memory.bda.field = (val))
#define FIELD_SIZEOF(type, field) sizeof(((type *)0)->field)
#define GET_FARVAR(seg, var) (memory.words[(uintptr_t)&(var) / 2])
#define SET_FARVAR(seg, var, val) (GET_FARVAR(seg, var) = (val))
#define KF1_101KBD 0x10
#define F_ZF 0x40
#define F_IF 0x200
#define dprintf(...) ((void)0)
struct bregs { u16 flags, ax; };
static void yield(void) {}
static void yield_toirq(void) { assert(0); }
static int breaks;
static void call16_int(int n, struct bregs *r)
{
    assert(n == 0x1b && r->flags == F_IF);
    breaks++;
}
"""
checks = r"""
static void geometry(u16 start, u16 end, u16 head, u16 tail)
{
    SET_BDA(kbd_buf_start_offset, start);
    SET_BDA(kbd_buf_end_offset, end);
    SET_BDA(kbd_buf_head, head);
    SET_BDA(kbd_buf_tail, tail);
}
static void read_key(u16 expected)
{
    struct bregs r = {0};
    dequeue_key(&r, 0, 1);
    assert(!(r.flags & F_ZF) && r.ax == expected);
    dequeue_key(&r, 1, 1);
    assert(r.ax == expected);
}
int main(void)
{
    struct bregs r = {0};
    memset(&memory, 0xa5, sizeof(memory));
    kbd_init();
    assert(GET_BDA(kbd_buf_head) == 0x1e && GET_BDA(kbd_buf_tail) == 0x1e);
    for (unsigned i = 0; i < 32; i++)
        assert(!GET_BDA(kbd_buf[i]));
    for (unsigned pass = 0; pass < 32; pass++) {
        for (unsigned i = 0; i < 15; i++)
            assert(enqueue_key(0x1e61 + i));
        assert(!enqueue_key(0x7777));
        for (unsigned i = 0; i < 15; i++)
            read_key(0x1e61 + i);
        dequeue_key(&r, 0, 1);
        assert(r.flags & F_ZF);
    }
    static const u16 bad[][4] = {
        {0, 0, 0, 0}, {0x1f, 0x3e, 0x1f, 0x1f},
        {0x1e, 0x20, 0x1e, 0x1e}, {0x1e, 0x40, 0x1e, 0x3e},
        {0x1e, 0x3e, 0x1a, 0x72}, {0x80, 0x84, 0x80, 0x82},
        {0x1e, 0x3e, 0xffff, 0xffff}, {0xfffe, 0, 0xfffe, 0xfffe}
    };
    for (unsigned i = 0; i < sizeof(bad)/sizeof(bad[0]); i++) {
        geometry(bad[i][0], bad[i][1], bad[i][2], bad[i][3]);
        memory.words[0x72/2] = 0x1234;
        assert(enqueue_key(0x1e61));
        assert(memory.words[0x72/2] == 0x1234);
        read_key(0x1e61);
        geometry(bad[i][0], bad[i][1], bad[i][2], bad[i][3]);
        dequeue_key(&r, 0, 1);
        assert(r.flags & F_ZF);
        geometry(bad[i][0], bad[i][1], bad[i][2], bad[i][3]);
        kbd_ctrl_break(1);
        read_key(0);
    }
    geometry(0x200, 0x208, 0x206, 0x206);
    assert(enqueue_key(0x1e61));
    assert(GET_BDA(kbd_buf_tail) == 0x200);
    read_key(0x1e61);
    geometry(0x200, 0x208, 0, 0xffff);
    assert(enqueue_key(0x3062));
    assert(GET_BDA(kbd_buf_start_offset) == 0x200);
    read_key(0x3062);
    kbd_ctrl_break(1);
    read_key(0);
    assert(breaks == 9);
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-kbd-ring-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + ring + ctrl + checks)
    # Firmware offsets are 16-bit integers; the host pointer is wider.
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-int-to-pointer-cast", str(source), "-o", str(binary)],
                   check=True)
    subprocess.run([str(binary)], check=True)
print("SeaBIOS BDA keyboard ring: wrap, full, empty, malformed, relocated and break checks passed")
