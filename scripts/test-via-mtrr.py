#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test physical address-width selection in the production MTRR setup."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/fw/mtrr.c").read_text()
body = source[source.index("#define MSR_MTRRcap"):]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
#define CONFIG_MTRR_INIT 1
#define CPUID_MTRR (1u << 12)
#define CPUID_MSR (1u << 5)
#define dprintf(...) ((void)0)
static int RamSize = 128 * 1024 * 1024;
static u32 pcimem_start = 0xe0000000u;
static u32 vendor, signature, max_extended, width, features, cap;
static unsigned writes;
static u64 msrs[0x300];
static void cpuid(u32 index, u32 *a, u32 *b, u32 *c, u32 *d)
{
    *a = *b = *c = *d = 0;
    if (index == 0) {
        *a = 1;
        if (vendor == 1) {
            *b = 0x746e6543u; *d = 0x48727561u; *c = 0x736c7561u;
        } else {
            *b = 0x756e6547u; *d = 0x49656e69u; *c = 0x6c65746eu;
        }
    } else if (index == 1) {
        *a = signature; *d = features;
    } else if (index == 0x80000000u) {
        *a = max_extended;
    } else if (index == 0x80000008u) {
        assert(max_extended >= index && max_extended < 0xc0000000u);
        *a = width;
    } else {
        assert(0);
    }
}
static u64 rdmsr(u32 index)
{
    assert(index == 0xfe);
    return cap;
}
static void wrmsr_smp(u32 index, u64 value)
{
    assert(index < 0x300);
    writes++;
    msrs[index] = value;
}
"""
checks = r"""
static void check(u32 v, u32 sig, u32 ext, u32 bits, u32 expected)
{
    vendor = v; signature = sig; max_extended = ext; width = bits;
    writes = 0;
    mtrr_setup();
    if (!expected) {
        assert(!writes);
        return;
    }
    assert(writes && msrs[0x200] == 0xe0000000u);
    assert(msrs[0x201] == ((((1ull << expected) - 1) &
                             0xffffffffe0000000ull) | 0x800));
    assert(msrs[0x2ff] == 0xc06);
}
int main(void)
{
    cap = 0x108;
    features = CPUID_MTRR | CPUID_MSR;
    check(1, 0x660, 0x80000005u, 0, 32); // Samuel
    check(1, 0x678, 0x80000006u, 0, 32); // Ezra
    check(1, 0x698, 0x80000006u, 0, 32); // Nehemiah
    check(0, 0x683, 0, 0, 36); // keep prior generic fallback
    check(1, 0x540, 0, 0, 36); // no family-6 override
    check(1, 0x6f0, 0x80000008u, 40, 40);
    for (unsigned bits = 0; bits <= 255; bits++)
        check(0, 0x600, 0x80000008u, bits,
              bits >= 32 && bits <= 52 ? bits : 0);
    features = CPUID_MSR;
    check(1, 0x660, 0, 0, 0);
    features = CPUID_MTRR;
    check(1, 0x660, 0, 0, 0);
    features = CPUID_MTRR | CPUID_MSR;
    cap = 8;
    check(1, 0x660, 0, 0, 0);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-via-mtrr-") as tmp:
    program = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    program.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("VIA MTRR physical-width and initialization checks passed")
