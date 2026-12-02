#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify finite boot-menu waits without timer IRQ delivery."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
boot = (root / "src/boot.c").read_text()
start = boot.index("int\nget_keystroke_full(")
end = boot.index("// Read a keystroke - waiting up to", start)
drain = boot.index("static void\ndrain_boot_keys(")
drain_end = boot.index("// Show IPL option menu.", drain)
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint32_t u32;
static unsigned now, polls, key_at, raw_reads, yields, drain_reads;
static int check_for_keystroke(void) { return ++polls == key_at; }
static int get_raw_keystroke(void) { raw_reads++; return 0x4300; }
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
