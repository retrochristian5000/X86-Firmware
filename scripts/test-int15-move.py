#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Validate the actual INT 15h/87h descriptor preflight on the host."""
from pathlib import Path
import subprocess
import tempfile
import shutil

src = (Path(__file__).resolve().parents[1] / "src/system.c").read_text()
body = src[src.index("#define COMPAQ_ROM_REPLACEMENT_CTL"):
           src.index("static void\nhandle_1587")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define GDT_G (1ULL << 55)
static int qemu = 1;
#define CONFIG_QEMU qemu
#define GET_GLOBAL(x) (x)
static struct { u64 start, size; } e820_list[2];
static int e820_count;

static u64 descriptor(u32 base, u32 limit, u8 access, int gran)
{
    return (limit & 0xffffULL) | ((u64)(limit & 0xf0000) << 32)
        | ((u64)(base & 0xffffff) << 16)
        | ((u64)(base & 0xff000000) << 32)
        | ((u64)access << 40) | (gran ? GDT_G : 0);
}
"""
checks = r"""
int main(void)
{
    const u32 bases[] = {0, 0x20000, 0x110000, 0x12345678, 0xffff0000,
                         0xffff0001, 0xffffffff};
    const u32 limits[] = {0, 1, 0x1f, 0xfffe, 0xffff, 0x10000, 0xfffff};
    const u32 counts[] = {0, 2, 4, 32, 65534, 65536};
    for (unsigned b = 0; b < sizeof(bases)/sizeof(*bases); b++)
        for (unsigned l = 0; l < sizeof(limits)/sizeof(*limits); l++)
            for (unsigned n = 0; n < sizeof(counts)/sizeof(*counts); n++)
                for (int g = 0; g < 2; g++)
                    for (unsigned a = 0; a < 256; a++)
                        for (int w = 0; w < 2; w++) {
                            u64 d = descriptor(bases[b], limits[l], a, g);
                            u64 capacity = (u64)limits[l] + 1;
                            if (g)
                                capacity *= 4096;
                            int valid = (a & 0x80) && (a & 0x10)
                                && !(a & 8) && !(a & 4)
                                && (!w || (a & 2)) && counts[n]
                                && counts[n] <= capacity
                                && (u64)bases[b] + counts[n] <= (1ULL << 32);
                            assert(gdt_desc_base(d) == bases[b]);
                            assert(move_desc_valid(d, counts[n], w) == valid);
                        }
    u64 dst = descriptor(COMPAQ_ROM_REPLACEMENT_CTL, 1, 0x92, 0);
    assert(compaq_shadow_probe(dst, 1));
    assert(!compaq_shadow_probe(dst, 2));
    assert(!compaq_shadow_probe(descriptor(0x100000, 1, 0x92, 0), 1));
    qemu = 0;
    assert(!compaq_shadow_probe(dst, 1));
    qemu = 1;
    e820_count = 1;
    e820_list[0].start = COMPAQ_ROM_REPLACEMENT_CTL - 1;
    e820_list[0].size = 1;
    assert(compaq_shadow_probe(dst, 1));
    e820_list[0].size = 2;
    assert(!compaq_shadow_probe(dst, 1));
    e820_list[0].start = COMPAQ_ROM_REPLACEMENT_CTL + 1;
    e820_list[0].size = 1;
    assert(!compaq_shadow_probe(dst, 1));
    e820_list[0].start++;
    assert(compaq_shadow_probe(dst, 1));
    e820_list[0].start = 0x100000;
    e820_list[0].size = 0x90000000;
    assert(!compaq_shadow_probe(dst, 1));
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-int15-move-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + body + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("INT 15h/87h: 301056 descriptor cases and 8 shadow probe checks passed")
