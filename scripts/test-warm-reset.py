#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check firmware-requested reboot setup in both calling modes."""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
stacks = (ROOT / "src/stacks.c").read_text()
start = stacks.index("void\nreset(void)")
end = stacks.index("\n}", start) + 2
bda = (ROOT / "src/std/bda.h").read_text()
flag = next(line for line in bda.splitlines()
            if line.startswith("#define BDA_WARM_BOOT "))
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <setjmp.h>
#define __noreturn __attribute__((noreturn))
#define CMOS_RESET_CODE 0x0f
#define SEGOFF(s, o) (((uint32_t)(s) << 16) | (uint16_t)(o))
static struct { uint32_t jump; uint16_t soft_reset_flag; } bda;
static uint8_t shutdown_code;
static int mode16, disabled, calls16;
static jmp_buf done;
#define MODE16 mode16
#define SET_BDA(field, value) (bda.field = (value))
static void irq_disable(void) { disabled = 1; }
static void rtc_write(uint8_t reg, uint8_t value)
{
    assert(disabled && reg == CMOS_RESET_CODE);
    shutdown_code = value;
}
void __noreturn reset_vector(void)
{
    assert(disabled && !shutdown_code);
    assert(bda.jump == 0 && bda.soft_reset_flag == 0x1234);
    assert(calls16 == !mode16);
    longjmp(done, 1);
}
static void call16(int a, int b, void (*target)(void))
{
    assert(a == 0 && b == 0);
    calls16++;
    target();
}
"""
checks = r"""
int main(void)
{
    for (mode16 = 0; mode16 < 2; mode16++) {
        for (unsigned code = 0; code < 256; code++) {
            disabled = calls16 = 0;
            shutdown_code = code;
            bda.jump = 0x12345678;
            bda.soft_reset_flag = 0xffff;
            if (!setjmp(done))
                reset();
        }
    }
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-warm-reset-") as tmp:
    source = Path(tmp) / "reset.c"
    binary = Path(tmp) / "reset"
    source.write_text(flag + "\n" + stub + stacks[start:end] + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("SeaBIOS warm reboot: 512 cases passed")
