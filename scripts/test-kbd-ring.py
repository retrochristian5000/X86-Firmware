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
typematic = kbd[kbd.index("// IBM AT/PS/2 typematic rate"):kbd.index("// store key-stroke")]
capability = kbd[kbd.index("static void\nhandle_1609("):kbd.index("// GET KEYBOARD ID")]
ps2 = (root / "src/hw/ps2port.h").read_text()
typematic_command = next(line for line in ps2.splitlines()
                         if line.startswith("#define ATKBD_CMD_SETREP "))
ctrl = kbd[kbd.index("static void\nkbd_set_flag"):kbd.index("static void\nkbd_sysreq")]
table = kbd[kbd.index("#define none 0"):kbd.index("u16 ascii_to_keycode")]
translate = kbd[kbd.index("static void\n__process_key"):kbd.index("void\nprocess_key(")]
bda = (root / "src/std/bda.h").read_text()
defines = "\n".join(line for line in bda.splitlines()
                    if line.startswith(("#define KF0_", "#define KF1_",
                                        "#define BDA_BREAK_PENDING ")))
stub = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define VARLOW
#define VAR16
#define GET_GLOBAL(x) (x)
#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
struct bios_data_area_s {
    u8 prefix[0x17];
    u16 kbd_flag0;
    u8 alt_keypad;
    u16 kbd_buf_head, kbd_buf_tail;
    u8 kbd_buf[32];
    u8 pad[0x71 - 0x3e], break_flag;
    u16 soft_reset_flag;
    u8 pad1[0x80 - 0x74];
    u16 kbd_buf_start_offset, kbd_buf_end_offset;
    u8 pad2[0x96 - 0x84], kbd_flag1;
    u8 rest[0x100 - 0x97];
} __attribute__((packed));
_Static_assert(offsetof(struct bios_data_area_s, break_flag) == 0x71, "BDA");
_Static_assert(offsetof(struct bios_data_area_s, kbd_buf_head) == 0x1a, "BDA");
static union {
    struct bios_data_area_s bda;
    u16 words[32768];
} memory;
#define GET_BDA(field) (memory.bda.field)
#define SET_BDA(field, val) (memory.bda.field = (val))
#define FIELD_SIZEOF(type, field) sizeof(((type *)0)->field)
#define GET_FARVAR(seg, var) (memory.words[(uintptr_t)&(var) / 2])
#define SET_FARVAR(seg, var, val) (GET_FARVAR(seg, var) = (val))
#define F_ZF 0x40
#define F_IF 0x200
#define dprintf(...) ((void)0)
struct bregs {
    u16 flags;
    union { u16 ax; struct { u8 al, ah; }; };
    union { u16 bx; struct { u8 bl, bh; }; };
};
static int ps2_enabled = 1, usb_active, repeat_calls;
static u8 repeat_byte;
#define CONFIG_PS2PORT ps2_enabled
static int usb_kbd_active(void) { return usb_active; }
static int ps2_kbd_command(int command, u8 *param)
{
    assert(command == ATKBD_CMD_SETREP && param);
    repeat_calls++;
    repeat_byte = *param;
    return 0;
}
static void yield(void) {}
static int inject_key;
u8 enqueue_key(u16 keycode);
static void yield_toirq(void)
{
    assert(inject_key);
    assert(enqueue_key(inject_key));
    inject_key = 0;
}
static void kbd_prtscr(int release) { (void)release; assert(0); }
static void kbd_sysreq(int release) { (void)release; assert(0); }
static void reset(void) { assert(0); }
static int breaks;
static void call16_int(int n, struct bregs *r)
{
    assert(n == 0x1b && r->flags == F_IF);
    assert(GET_BDA(break_flag) & BDA_BREAK_PENDING);
    assert(GET_BDA(kbd_buf_head) != GET_BDA(kbd_buf_tail));
    assert(memory.words[GET_BDA(kbd_buf_head) / 2] == 0);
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
/* ANSI.SYS /K selects legacy INT 16h; the default uses enhanced reads. */
static void check_console_keys(void)
{
    static const u16 cases[][3] = {
        {0x1e61, 0x1e61, 0x1e61}, {0x4be0, 0x4b00, 0x4be0},
        {0xe00d, 0x1c0d, 0xe00d}, {0xe00a, 0x1c0a, 0xe00a},
        {0xe02f, 0x352f, 0xe02f},
        {0x00e0, 0x00e0, 0x00e0}, {0x00f0, 0x00f0, 0x00f0}
    };
    for (unsigned i = 0; i < sizeof(cases)/sizeof(cases[0]); i++) {
        for (int mode = 0; mode <= 1; mode++) {
            struct bregs r = {.flags = F_ZF};
            u16 head = GET_BDA(kbd_buf_head);
            assert(enqueue_key(cases[i][0]));
            assert(enqueue_key(0x3062));
            u16 tail = GET_BDA(kbd_buf_tail);
            dequeue_key(&r, 0, 0);
            assert(!(r.flags & F_ZF) && r.ax == cases[i][1]);
            dequeue_key(&r, 0, 1);
            assert(!(r.flags & F_ZF) && r.ax == cases[i][2]);
            assert(GET_BDA(kbd_buf_head) == head && GET_BDA(kbd_buf_tail) == tail);
            dequeue_key(&r, 1, mode);
            assert(r.ax == cases[i][mode + 1]);
            assert(GET_BDA(kbd_buf_head) != head && GET_BDA(kbd_buf_tail) == tail);
            dequeue_key(&r, 1, !mode);
            assert(r.ax == 0x3062);
            for (int peek = 0; peek <= 1; peek++) {
                dequeue_key(&r, 0, peek);
                assert(r.flags & F_ZF);
            }
            assert(GET_BDA(kbd_buf_head) == tail);
        }
    }
    SET_BDA(kbd_flag0, 0);
    kbd_set_modifier(0, 0, KF0_CTRLACTIVE, KF0_LCTRL, KF1_RCTRL);
    kbd_set_modifier(0, 1, KF0_CTRLACTIVE, KF0_LCTRL, KF1_RCTRL);
    kbd_set_modifier(1, 0, KF0_CTRLACTIVE, KF0_LCTRL, KF1_RCTRL);
    assert(GET_BDA(kbd_flag0) & KF0_CTRLACTIVE);
    kbd_set_modifier(1, 1, KF0_CTRLACTIVE, KF0_LCTRL, KF1_RCTRL);
    assert(!(GET_BDA(kbd_flag0) & KF0_CTRLACTIVE));
}

/* IBM PS/2 BIOS 2-105: legacy polling consumes incompatible entries
 * but leaves the first compatible key in the ring. Enhanced polling
 * must leave even the enhanced-only keys available. */
static void check_filtered_keys(void)
{
    static const u16 incompatible[] = {
        0x8500, 0x8600, 0x8700, 0x8c00, 0x91e0, 0xa500, 0x01f0, 0x4bf0
    };
    for (unsigned i = 0; i < ARRAY_SIZE(incompatible); i++) {
        kbd_init();
        assert(enqueue_key(incompatible[i]));
        assert(enqueue_key(0x1c0d));
        struct bregs r = {.flags = F_ZF};
        u16 head = GET_BDA(kbd_buf_head);
        dequeue_key(&r, 0, 1);
        u16 enhanced = incompatible[i];
        if ((enhanced & 0xff) == 0xf0)
            enhanced &= 0xff00;
        assert(!(r.flags & F_ZF) && r.ax == enhanced);
        assert(GET_BDA(kbd_buf_head) == head);
        dequeue_key(&r, 0, 0);
        assert(!(r.flags & F_ZF) && r.ax == 0x1c0d);
        assert(GET_BDA(kbd_buf_head) == head + 2);
        dequeue_key(&r, 1, 0);
        assert(r.ax == 0x1c0d);
        dequeue_key(&r, 0, 0);
        assert(r.flags & F_ZF);

        /* A queue containing only incompatible keys must report empty. */
        assert(enqueue_key(incompatible[i]));
        dequeue_key(&r, 0, 0);
        assert(r.flags & F_ZF);
        assert(GET_BDA(kbd_buf_head) == GET_BDA(kbd_buf_tail));

        /* Blocking legacy read skips the incompatible head and waits. */
        assert(enqueue_key(incompatible[i]));
        inject_key = 0x0231;
        dequeue_key(&r, 1, 0);
        assert(r.ax == 0x0231 && !inject_key);
    }
    /* Scan-code 84h is still a standard Ctrl+PageUp. */
    assert(enqueue_key(0x84e0));
    struct bregs r = {0};
    dequeue_key(&r, 1, 0);
    assert(r.ax == 0x8400);
}

static void check_typematic(void)
{
    struct bregs r = {.al = 5};
    handle_1609(&r);
    assert(r.al == 0x34);
    for (unsigned delay = 0; delay < 4; delay++) {
        for (unsigned rate = 0; rate < 32; rate++) {
            int before = repeat_calls;
            r.al = 5;
            r.bh = delay;
            r.bl = rate;
            handle_1603(&r);
            assert(repeat_calls == before + 1);
            assert(repeat_byte == delay * 32 + rate);
        }
    }
    int before = repeat_calls;
    r.al = 5; r.bh = 4; r.bl = 0;
    handle_1603(&r);
    r.bh = 0; r.bl = 32;
    handle_1603(&r);
    r.al = 0; r.bl = 0;
    handle_1603(&r);
    assert(repeat_calls == before);
    for (unsigned i = 0; i < 2; i++) {
        ps2_enabled = i;
        usb_active = i;
        r.al = 5;
        handle_1603(&r);
        assert(repeat_calls == before);
        handle_1609(&r);
        assert(r.al == 0x30);
    }
    usb_active = 0;
    ps2_enabled = 1;
}

static void check_startup_keys(void)
{
    static const u8 scans[] = {0x3f, 0x42};
    static const u16 expected[][3] = {
        {0x3f00, 0x5800, 0x6200}, {0x4200, 0x5b00, 0x6500}
    };
    for (unsigned i = 0; i < sizeof(scans); i++) {
        for (int modifier = 0; modifier < 4; modifier++) {
            for (int mode = 0; mode <= 1; mode++) {
                struct bregs r = {.flags = F_ZF};
                kbd_init();
                SET_BDA(kbd_flag0, 0);
                if (modifier == 1)
                    __process_key(0x2a);
                if (modifier == 2)
                    __process_key(0x1d);
                if (modifier == 3) {
                    __process_key(0xe0);
                    __process_key(0x1d);
                }
                __process_key(scans[i]);
                __process_key(scans[i] | 0x80);
                if (modifier == 1)
                    __process_key(0xaa);
                if (modifier == 2)
                    __process_key(0x9d);
                if (modifier == 3) {
                    __process_key(0xe0);
                    __process_key(0x9d);
                }
                u16 head = GET_BDA(kbd_buf_head);
                u16 want = expected[i][modifier == 3 ? 2 : modifier];
                assert(!(GET_BDA(kbd_flag0) & (KF0_LSHIFT | KF0_CTRLACTIVE)));
                dequeue_key(&r, 0, mode);
                assert(!(r.flags & F_ZF) && r.ax == want);
                assert(GET_BDA(kbd_buf_head) == head);
                dequeue_key(&r, 1, mode);
                assert(r.ax == want);
                dequeue_key(&r, 0, mode);
                assert(r.flags & F_ZF);
            }
        }
    }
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
        kbd_ctrl_break();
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
    kbd_ctrl_break();
    read_key(0);
    assert(breaks == 9);

    // Warm initialization clears the sticky break status.
    kbd_init();
    assert(GET_BDA(break_flag) == 0);
    SET_BDA(kbd_flag0, 0);
    SET_BDA(soft_reset_flag, 0x1234);
    assert(enqueue_key(0x1e61));
    kbd_scroll_lock(0, 0);
    kbd_scroll_lock(0, 0);
    assert(GET_BDA(kbd_flag0) & KF0_SCROLLACTIVE);
    kbd_scroll_lock(1, 0);
    assert(breaks == 9 && GET_BDA(break_flag) == 0);
    read_key(0x1e61);

    // Extended make fires once; release does not flush new input.
    SET_BDA(break_flag, 0x15);
    assert(enqueue_key(0x3062));
    kbd_scroll_lock(0, 1);
    assert(breaks == 10 && GET_BDA(break_flag) == 0x95);
    read_key(0);
    assert(enqueue_key(0x2e63));
    kbd_scroll_lock(1, 1);
    assert(breaks == 10);
    read_key(0x2e63);
    assert(GET_BDA(break_flag) == 0x95);

    // Legacy Ctrl+Scroll Lock is not a lock toggle or typematic break.
    SET_BDA(kbd_flag0, KF0_CTRLACTIVE | KF0_SCROLLACTIVE);
    kbd_scroll_lock(0, 0);
    assert(breaks == 11);
    kbd_scroll_lock(0, 0);
    assert(breaks == 11);
    read_key(0);
    SET_BDA(kbd_flag0, GET_BDA(kbd_flag0) & ~KF0_CTRLACTIVE);
    kbd_scroll_lock(1, 0);
    assert(GET_BDA(kbd_flag0) == KF0_SCROLLACTIVE);
    assert(GET_BDA(soft_reset_flag) == 0x1234);
    kbd_init();
    assert(GET_BDA(break_flag) == 0);
    check_console_keys();
    check_filtered_keys();
    check_typematic();
    check_startup_keys();
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-kbd-ring-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(defines + "\n" + typematic_command + "\n" + stub
                      + ring + typematic + capability + table + ctrl
                      + translate + checks)
    # Firmware offsets are 16-bit integers; the host pointer is wider.
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-int-to-pointer-cast", str(source), "-o", str(binary)],
                   check=True)
    subprocess.run([str(binary)], check=True)
print("SeaBIOS BDA keyboard ring: wrap, full, empty, malformed, relocated, break and console, startup-key, legacy filtering and 128 typematic values passed")
