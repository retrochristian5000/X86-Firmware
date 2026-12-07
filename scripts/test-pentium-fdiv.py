#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the exact POST x87 probe on a native x86 test host."""
from pathlib import Path
import platform
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
if platform.machine().lower() not in ("x86_64", "amd64", "i386", "i686"):
    print("Skipping native x87 test on non-x86 host")
    raise SystemExit(0)
source = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#include "pentium-fdiv.h"

int main(void)
{
    u16 cw = 0x077f, before, after, sw_before, sw_after;
    u64 stack;
    asm volatile("fninit; fldcw %0; fld1; fnstcw %1; fnstsw %2"
                 : "+m"(cw), "=m"(before), "=m"(sw_before) :: "memory");
    assert(pentium_fdiv_correct(pentium_fdiv_sample()));
    asm volatile("fnstcw %0; fnstsw %1; fstpl %2; fninit"
                 : "=m"(after), "=m"(sw_after), "=m"(stack) :: "memory");
    assert(before == cw && before == after && sw_before == sw_after);
    assert(stack == 0x3ff0000000000000ULL);
    assert(!pentium_fdiv_correct(0x3ff5570000000000ULL));
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-fdiv-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(source)
    subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-msoft-float", "-mno-sse", "-mno-mmx",
                    "-I" + str(root / "src"), str(c), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
print("Pentium FDIV sample and x87 state restoration passed")
