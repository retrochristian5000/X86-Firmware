#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise firmware CPUID range checks against historical CPU responses."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/x86.c").read_text()
body = source[source.index("void\ncpuid("):]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint32_t u32;
#define F_ID (1u << 21)
static u32 flags = 0x202, basic_max, ext_max;
static unsigned supported = 1, calls;
static u32 last;
static u32 save_flags(void) { return flags; }
static void restore_flags(u32 value)
{
    if (!supported)
        value = (value & ~F_ID) | (flags & F_ID);
    flags = value;
}
static void __cpuid(u32 index, u32 *a, u32 *b, u32 *c, u32 *d)
{
    calls++;
    last = index;
    *a = index == 0 ? basic_max :
         index == 0x80000000u ? ext_max : 0x1234;
    *b = 0x68747541; *d = 0x69746e65; *c = 0x444d4163;
}
"""
checks = r"""
static void query(u32 leaf, unsigned n, int valid)
{
    u32 a = 1, b = 2, c = 3, d = 4;
    calls = 0;
    cpuid(leaf, &a, &b, &c, &d);
    assert(flags == 0x202 && calls == n);
    if (valid)
        assert(last == leaf && b == 0x68747541 &&
               d == 0x69746e65 && c == 0x444d4163);
    else
        assert(!(a | b | c | d));
}
int main(void)
{
    supported = 0;
    query(0, 0, 0);
    query(1, 0, 0);
    supported = 1;
    basic_max = 0;
    query(0, 1, 1);
    query(1, 1, 0);
    basic_max = 1;
    query(1, 2, 1);
    query(2, 1, 0);
    ext_max = 0;
    query(0x80000000u, 1, 1);
    query(0x80000001u, 1, 0);
    ext_max = 0x80000005u;
    query(0x80000001u, 2, 1);
    query(0x80000004u, 2, 1);
    query(0x80000005u, 2, 1);
    query(0x80000006u, 1, 0);
    ext_max = 0x80000006u;
    query(0x80000006u, 2, 1);
    query(0x80000008u, 1, 0);
    ext_max = 0x80000008u;
    query(0x80000008u, 2, 1);
    ext_max = 0xffffffffu;
    query(0x80000001u, 1, 0);
    query(0x40000000u, 1, 1);
    query(0xc0000000u, 1, 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-cpuid-") as temp:
    program = Path(temp) / "test.c"
    binary = Path(temp) / "test"
    program.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("CPUID availability and namespace checks passed")
