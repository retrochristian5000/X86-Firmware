#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual keyboard interception and modifier/reboot logic."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
kbd = (root / "src/kbd.c").read_text()
bda = (root / "src/std/bda.h").read_text()
defines = "\n".join(line for line in bda.splitlines()
                    if line.startswith(("#define KF0_", "#define KF1_")))
flags = kbd[kbd.index("static void\nkbd_set_flag("):
            kbd.index("static void\nkbd_ctrl_break(")]
keys = kbd[kbd.index("static void\n__process_key("):]
# Keep the complete special-key switch and real interception wrapper;
# replace ordinary key translation (unrelated to warm reboot) with a stub.
start = keys.index("    // Handle generic keys")
end = keys.index("\nvoid\nprocess_key(", start)
keys = keys[:start] + "    ordinary++;\n}\n" + keys[end:]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define CONFIG_KEYBOARD 1
#define CONFIG_KBD_CALL_INT15_4F 1
#define F_IF 0x200
#define F_CF 1
static struct { u16 kbd_flag0; u8 kbd_flag1; } bda;
#define GET_BDA(field) (bda.field)
#define SET_BDA(field, value) (bda.field = (value))
struct bregs { unsigned eax, flags; };
static unsigned calls, reboots, ordinary, hook_at_reset;
static int hook_action;
static void call16_int(int n, struct bregs *br)
{
    assert(n == 0x15 && (br->eax >> 8) == 0x4f);
    assert(br->flags == (F_IF | F_CF));
    calls++;
    if (hook_action == 1)
        br->flags &= ~F_CF;
    if (hook_action == 2)
        br->eax = 0x4f1e;
}
static void reset(void) { reboots++; hook_at_reset = calls; }
static void kbd_scroll_lock(int a, int b) { (void)a; (void)b; }
static void kbd_prtscr(int a) { (void)a; }
static void kbd_sysreq(int a) { (void)a; }
"""
checks = r"""
static void fresh(void)
{
    memset(&bda, 0, sizeof(bda));
    calls = reboots = ordinary = hook_at_reset = 0;
    hook_action = 0;
}
static void right(u8 scan)
{
    process_key(0xe0);
    process_key(scan);
}
int main(void)
{
    fresh();
    process_key(0x1d); process_key(0x38); right(0x53);
    assert(reboots == 1 && calls == 4 && hook_at_reset == 4);

    fresh();
    right(0x1d); right(0x38); right(0x53);
    assert(reboots == 1 && calls == 6 && hook_at_reset == 6);

    /* Releasing either side must preserve the still-held counterpart. */
    for (int release_right = 0; release_right < 2; release_right++) {
        fresh();
        process_key(0x1d); right(0x1d);
        process_key(0x38); right(0x38);
        if (release_right) {
            right(0x9d); right(0xb8);
        } else {
            process_key(0x9d); process_key(0xb8);
        }
        assert((bda.kbd_flag0 & (KF0_CTRLACTIVE | KF0_ALTACTIVE)) ==
               (KF0_CTRLACTIVE | KF0_ALTACTIVE));
        right(0x53);
        assert(reboots == 1 && hook_at_reset == calls);
        if (release_right) {
            process_key(0x9d); process_key(0xb8);
        } else {
            right(0x9d); right(0xb8);
        }
        assert(!(bda.kbd_flag0 & (KF0_CTRLACTIVE | KF0_ALTACTIVE)));
        right(0x53);
        assert(reboots == 1);
    }

    fresh();
    process_key(0x1d); process_key(0x38);
    hook_action = 1;
    process_key(0x53);
    assert(reboots == 0 && calls == 3 && ordinary == 0);
    hook_action = 2;
    process_key(0x53);
    assert(reboots == 0 && ordinary == 1);
    hook_action = 0;
    process_key(0xd3);
    assert(reboots == 0);
    process_key(0x53);
    assert(reboots == 1 && hook_at_reset == calls);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-altboot-") as tmp:
    work = Path(tmp)
    (work / "test.c").write_text(defines + "\n" + stub + flags + keys + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(work / "test.c"), "-o", str(work / "test")], check=True)
    subprocess.run([str(work / "test")], check=True)
print("SeaBIOS keyboard interception and reboot chord checks passed")
