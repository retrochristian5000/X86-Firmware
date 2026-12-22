#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Compile the actual Phoenix big-memory handlers against fixed E820 maps."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/system.c").read_text()
part1 = src[src.index("static void\nhandle_1588("):
            src.index("// AMI PCI BIOS extended-memory query")]
part2 = src[src.index("static void\nhandle_15e801("):
            src.index("static void\nhandle_15e820(")]
dispatch = src[src.index("static void\nhandle_15e8XX("):
               src.index("static void\nhandle_15XX(")]
stub = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
/* src/types.h rejects LP64 compilers by design; supply its types here. */
#define __TYPES_H
typedef uint8_t u8;
typedef int8_t s8;
typedef uint16_t u16;
typedef int16_t s16;
typedef uint32_t u32;
typedef int32_t s32;
typedef uint64_t u64;
typedef int64_t s64;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))
#include "legacy-memory.h"
#define GET_GLOBAL(x) (x)
#define RET_EUNSUPPORTED 0x86
#define R32(full, low) union { u32 full; struct { u16 low, low##_high; }; }
struct bregs {
    R32(eax, ax);
    R32(ebx, bx);
    R32(ecx, cx);
    R32(edx, dx);
    u8 al;
    int cf;
};
static u32 LegacyExtendedRam, LegacyRamAbove16M;
static u8 LegacyOs2Memory;
static int e820_calls;
static void set_success(struct bregs *r) { r->cf = 0; }
static void set_code_unimplemented(struct bregs *r, unsigned code)
{
    r->cf = 1;
    r->ax = (r->ax & 0xff) | (code << 8);
}
static void handle_15e820(struct bregs *r)
{
    e820_calls++;
    set_success(r);
}
"""
checks = r"""
static struct bregs dirty(unsigned function)
{
    return (struct bregs){ .eax=0xdead0000u | function,
        .ebx=0xbeef0000, .ecx=0xabcd0000, .edx=0xfedc0000,
        .al=function & 0xff, .cf=1 };
}
static void check(const struct e820entry *map, int count,
                  unsigned low, unsigned high, unsigned total)
{
    LegacyExtendedRam = legacy_contiguous_ram(map, count, LEGACY_ONE_MIB);
    LegacyRamAbove16M = legacy_contiguous_ram(map, count, LEGACY_16_MIB);
    struct bregs r = dirty(0xe881);
    handle_15e8(&r);
    assert(!r.cf && r.eax == low && r.ecx == low);
    assert(r.ebx == high && r.edx == high);
    r = dirty(0xe801);
    handle_15e8(&r);
    assert(!r.cf && r.ax == low && r.cx == low);
    assert(r.bx == high && r.dx == high);
    assert(r.ax_high == 0xdead && r.bx_high == 0xbeef);
    assert(r.cx_high == 0xabcd && r.dx_high == 0xfedc);
    r = dirty(0x8a00);
    handle_158a(&r);
    assert(!r.cf && ((u32)r.dx << 16 | r.ax) == total);
    assert(r.bx == 0 && r.cx == 0);
    r = dirty(0x8800);
    handle_1588(&r);
    assert(!r.cf && r.ax == (total > 64512 ? 64512 : total));
    LegacyOs2Memory = 1;
    r = dirty(0x8800);
    handle_1588(&r);
    assert(!r.cf && r.ax == (high > 768 ? low :
                            (total > 64512 ? 64512 : total)));
    r = dirty(0xe801);
    handle_15e8(&r);
    assert(!r.cf && r.ax == low && r.bx == high);
    r = dirty(0xe881);
    handle_15e8(&r);
    assert(!r.cf && r.eax == low && r.ebx == high);
    r = dirty(0x8a00);
    handle_158a(&r);
    assert(!r.cf && ((u32)r.dx << 16 | r.ax) == total);
    LegacyOs2Memory = 0;
}
int main(void)
{
    const struct e820entry normal[] = {{0x100000, 0x3f00000, E820_RAM}};
    check(normal, 1, 15360, 768, 64512);
    const struct e820entry large[] = {{0x100000, 0x7f00000, E820_RAM}};
    check(large, 1, 15360, 1792, 130048);
    const struct e820entry large_hole[] = {
        {0x100000, 0xe00000, E820_RAM},
        {0xf00000, 0x100000, E820_RESERVED},
        {0x1000000, 0x7000000, E820_RAM},
    };
    check(large_hole, 3, 14336, 1792, 14336);
    const struct e820entry hole[] = {
        {0x100000, 0xe00000, E820_RAM},
        {0xf00000, 0x100000, E820_RESERVED},
        {0x1000000, 0x3000000, E820_RAM},
    };
    check(hole, 3, 14336, 768, 14336);
    const struct e820entry reserved[] = {
        {0x100000, 0x700000, E820_RAM},
        {0x800000, 0x1000, E820_ACPI},
        {0x801000, 0x17ff000, E820_RAM},
    };
    check(reserved, 3, 7168, 256, 7168);
    const struct e820entry max[] = {{0x100000, 0x100000000ull, E820_RAM}};
    check(max, 1, 15360, 65280, 4193280);
    const struct e820entry partial[] = {{0x100000, 1023, E820_RAM}};
    check(partial, 1, 0, 0, 0);
    check(normal, 0, 0, 0, 0);
    struct bregs r = dirty(0xe820);
    handle_15e8(&r);
    assert(!r.cf && e820_calls == 1);
    r = dirty(0xe882);
    handle_15e8(&r);
    assert(r.cf && (r.ax >> 8) == RET_EUNSUPPORTED && e820_calls == 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-phoenix-memory-") as tmp:
    source = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    source.write_text(stub + part1 + part2 + dispatch + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-I" + str(root / "src"), str(source), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
print("Phoenix E881/8A memory queries and legacy ABI checks passed")
