#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise actual call16 A20 policy helpers without guest hardware."""
from pathlib import Path
import shutil
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/stacks.c").read_text()
restore = src[src.index("static void\ncall32_restore_a20"):
              src.index("// Restore state backed up during call32")]
override = src[src.index("static void\ncall16_override"):
               src.index("// 16bit handler code called from call16()")]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8;
#define GET_LOW(x) (x)
#define SET_LOW(x, v) ((x) = (v))
#define C16_BIG 1
#define ASSERT32FLAT() ((void)0)
#define BUILD_STACK_ADDR 0x7000
#define getesp() 0x6000
#define panic(x) abort()
static struct {
    u8 method, a20, boot_disable_a20;
} Call16Data;
static int fast, keyboard, disables;
static void i8042_disable_a20(void) { disables++; keyboard = 0; }
static void set_a20(int value) { fast = !!value; }
"""
checks = r"""
int main(void)
{
    for (int big = 0; big < 2; big++)
        for (int f = 0; f < 2; f++)
            for (int k = 0; k < 2; k++) {
                fast = f; keyboard = k; disables = 0;
                call16_override(big);
                call32_restore_a20();
                int close_both = CONFIG_QEMU && CONFIG_DISABLE_A20 && !big;
                assert(fast == (big || !CONFIG_DISABLE_A20));
                assert(keyboard == (close_both ? 0 : k));
                assert(disables == close_both);
                assert(!Call16Data.boot_disable_a20);
                /* Ordinary restore must never clear the other source. */
                keyboard = k;
                Call16Data.a20 = f;
                call32_restore_a20();
                assert(fast == f && keyboard == k);
                assert(disables == close_both);
            }
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-boot-a20-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + restore + override + checks)
    for qemu in (0, 1):
        for disable in (0, 1):
            subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                            f"-DCONFIG_QEMU={qemu}",
                            f"-DCONFIG_DISABLE_A20={disable}",
                            str(source), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True)
print("Boot A20 policy: 32 deterministic cases passed")
