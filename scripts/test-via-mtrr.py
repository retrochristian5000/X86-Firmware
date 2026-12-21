#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test physical address-width selection in the production MTRR setup."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/fw/mtrr.c").read_text()
body = source[source.index("#define MSR_MTRRcap"):]
smp = (root / "src/fw/smp.c").read_text()
replay = smp[smp.index("#define SMP_MSR_MAX"):
             smp.index("u32 MaxCountCPUs;")]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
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
static unsigned writes, warnings;
static u64 msrs[0x300], bsp[0x300];
static void warn_noalloc(void) { warnings++; }
static unsigned allocs, fail_alloc;
static void *malloc_high(u32 size)
{
    static u8 heap[96 * 16] __attribute__((aligned(8)));
    assert(size <= sizeof(heap));
    if (fail_alloc)
        return NULL;
    allocs++;
    return heap;
}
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
static void wrmsr(u32 index, u64 value)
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
    writes = warnings = smp_msr_count = 0;
    memset(msrs, 0, sizeof(msrs));
    mtrr_setup();
    if (!expected) {
        assert(!writes);
        return;
    }
    assert(writes && msrs[0x200] == 0xe0000000u);
    assert(msrs[0x201] == ((((1ull << expected) - 1) &
                             0xffffffffe0000000ull) | 0x800));
    assert(msrs[0x2ff] == 0xc06);
    assert(!warnings);
    assert(writes == 15u + 2u * (cap & 0xff));
    assert(smp_msr_count == writes);
    assert(smp_msr[0].index == 0x2ff && smp_msr[0].val == 0);
    assert(smp_msr[writes - 1].index == 0x2ff);
    assert(smp_msr[writes - 1].val == 0xc06);
    wrmsr_smp(0x3a, 1);
    memcpy(bsp, msrs, sizeof(bsp));
    unsigned recorded = writes;
    memset(msrs, 0xff, sizeof(msrs));
    // Only registers touched by the sequence must agree on the AP.
    smp_write_msrs();
    assert(writes == recorded * 2);
    for (unsigned i = 0; i < smp_msr_count; i++)
        assert(msrs[smp_msr[i].index] == bsp[smp_msr[i].index]);
}
int main(void)
{
    // Without replay storage the BSP must not be written either.
    fail_alloc = 1;
    wrmsr_smp(0x3a, 1);
    assert(!writes && warnings == 1 && !smp_msr && !smp_msr_count);
    fail_alloc = 0;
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
    // Every non-overlapping variable-register count must replay fully.
    for (unsigned pairs = 1; pairs <= 40; pairs++) {
        cap = 0x100 | pairs;
        check(0, 0x683, 0, 0, 36);
    }
    assert(smp_msr_count == 96);
    unsigned before = writes;
    wrmsr_smp(0x3a, 2);
    assert(writes == before && msrs[0x3a] == 1 && warnings == 1);
    cap = 0x129;
    check(0, 0x683, 0, 0, 0);
    assert(warnings == 1);
    cap = 0x1ff;
    check(0, 0x683, 0, 0, 0);
    assert(warnings == 1);
    // Preexisting recorded writes must not cause a partial MTRR sequence.
    cap = 0x10a;
    smp_msr_count = 64;
    writes = warnings = 0;
    mtrr_setup();
    assert(!writes && warnings == 1 && smp_msr_count == 64);
    // The table is allocated once and then reused.
    assert(allocs == 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-via-mtrr-") as tmp:
    program = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    program.write_text(stub + replay + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(program), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("MTRR physical-width and complete SMP replay checks passed")
