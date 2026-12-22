#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify finite boot-menu waits without timer IRQ delivery."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
boot = (root / "src/boot.c").read_text()
start = boot.index("static int\ncheck_for_keystroke(")
end = boot.index("int\nget_keystroke(int", start)
drain = boot.index("static void\ndrain_boot_keys(")
drain_end = boot.index("// Show IPL option menu.", drain)
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint32_t u32;
static unsigned now, polls, key_at, raw_reads, yields, drain_reads;
#define F_IF 0x200
#define F_ZF 0x40
struct bregs {
    uint16_t flags;
    union { uint16_t ax; struct { uint8_t al, ah; }; };
};
static uint16_t next_key = 0x4300;
static void call16_int(int num, struct bregs *br)
{
    assert(num == 0x16 && (br->flags & F_IF));
    if (br->ah == 0x11) {
        if (++polls == key_at)
            br->flags &= ~F_ZF;
        else
            br->flags |= F_ZF;
    } else {
        assert(br->ah == 0x10);
        raw_reads++;
        br->ax = next_key;
    }
}
static u32 timer_calc(u32 ms) { return now + ms; }
static int timer_check(u32 end) { return (int32_t)(now-end) >= 0; }
static void yield(void) { now++; yields++; }
static int get_keystroke(int ms) { assert(!ms); drain_reads++; return 0; }
"""
checks = r"""
int main(void)
{
    assert(get_keystroke_full(0) == -1 && !yields && !raw_reads);
    polls = 0;
    assert(get_keystroke_full(2500) == -1 && now == 2500);
    key_at = polls + 1;
    assert(get_keystroke_full(2500) == 0x4300 && raw_reads == 1);
    static const uint16_t cases[][2] = {
        {0x8600, 0x8600}, {0x4be0, 0x4b00},
        {0xe00d, 0x1c0d}, {0xe00a, 0x1c0a}, {0xe02f, 0x352f}
    };
    for (unsigned i = 0; i < sizeof(cases)/sizeof(cases[0]); i++) {
        next_key = cases[i][0];
        key_at = polls + 1;
        assert(get_keystroke_full(0) == cases[i][1]);
    }
    now = UINT32_MAX - 50;
    key_at = 0;
    assert(get_keystroke_full(200) == -1 && now == 149);
    drain_boot_keys();
    assert(drain_reads == 32);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-menu-") as tmp:
    work = Path(tmp)
    (work / "test.c").write_text(stub + boot[start:end]
                                 + boot[drain:drain_end] + checks)
    subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                    str(work / "test.c"), "-o", str(work / "test")], check=True)
    subprocess.run([str(work / "test")], check=True)
print("Boot-menu timer and bounded queue checks passed")
