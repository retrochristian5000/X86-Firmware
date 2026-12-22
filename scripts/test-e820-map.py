#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual E820 map builder with deterministic host fixtures."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/e820map.c").read_text()
body = src[src.index("// Info on e820 map location and size."):]
stub = r"""
#include <assert.h>
#include <setjmp.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define __TYPES_H
typedef uint32_t u32;
typedef uint64_t u64;
#include "e820map.h"
#include "post-selftest.h"
#define VARFSEG
#define BUILD_MAX_E820 4
static void dprintf_mock(int level, const char *fmt, ...)
{ (void)level; (void)fmt; }
#define dprintf dprintf_mock
static jmp_buf fault;
static int expect_fault;
static _Noreturn void panic(const char *fmt, ...)
{
    (void)fmt;
    if (!expect_fault)
        abort();
    longjmp(fault, 1);
}
"""
checks = r"""
static void check(int index, u64 start, u64 size, u32 type)
{
    assert(e820_list[index].start == start);
    assert(e820_list[index].size == size);
    assert(e820_list[index].type == type);
}
static void reset(void)
{
    e820_count = 0;
    e820_add(0x100000, 0x800000, E820_RAM);
}
static void reject(u64 start, u64 size, u32 type)
{
    expect_fault = 1;
    if (!setjmp(fault)) {
        e820_add(start, size, type);
        assert(!"invalid E820 map accepted");
    }
    expect_fault = 0;
}
static void normal(void)
{
    reset();
    e820_add(0x400000, 0x1000, E820_ACPI);
    assert(e820_count == 3);
    check(0, 0x100000, 0x300000, E820_RAM);
    check(1, 0x400000, 0x1000, E820_ACPI);
    check(2, 0x401000, 0x4ff000, E820_RAM);
    assert(!whp_post_e820_valid(e820_list, e820_count));
    assert(e820_is_used(0x400000, 1));
    assert(!e820_is_used(0x900000, 1));
    assert(!e820_is_used(0x400100, 0));
    e820_add(0x400000, 0x1000, E820_RAM);
    assert(e820_count == 1);
    check(0, 0x100000, 0x800000, E820_RAM);
    e820_remove(0x400000, 0x1000);
    assert(e820_count == 2);
    assert(!e820_is_used(0x400000, 0x1000));

}
static void overflow(void)
{
    reset();
    reject(UINT64_MAX - 8, 16, E820_RESERVED);
    assert(e820_count == 1);
    check(0, 0x100000, 0x800000, E820_RAM);
    assert(e820_is_used(UINT64_MAX - 8, 16));

}
static void full(void)
{
    // A genuinely full table must never silently lose a reservation.
    reset();
    e820_add(0x1000000, 0x1000, E820_RESERVED);
    e820_add(0x1100000, 0x1000, E820_NVS);
    e820_add(0x1200000, 0x1000, E820_RAM);
    assert(e820_count == BUILD_MAX_E820);
    // In-range updates which need no new record still work.
    e820_add(0x1201000, 0x1000, E820_RAM);
    check(3, 0x1200000, 0x2000, E820_RAM);
    reject(0x1300000, 0x1000, E820_RESERVED);
}
static void split_full(void)
{
    reset();
    e820_add(0x1000000, 0x1000, E820_RESERVED);
    e820_add(0x1100000, 0x1000, E820_NVS);
    e820_add(0x1200000, 0x1000, E820_RAM);
    reject(0x400000, 0x1000, E820_ACPI);
}
int main(int argc, char **argv)
{
    assert(argc == 2);
    switch (argv[1][0]) {
    case '0': normal(); break;
    case '1': overflow(); break;
    case '2': full(); break;
    case '3': split_full(); break;
    default: abort();
    }
    return 0;
}
"""
# Keep the actual implementation under test, not a translated model.
with tempfile.TemporaryDirectory() as tmp:
    cfile = Path(tmp) / "probe.c"
    binary = Path(tmp) / "probe"
    cfile.write_text(stub + body + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall",
                    "-Wextra", "-Werror", "-iquote", str(root / "src"),
                    str(cfile), "-o", str(binary)], check=True)
    results = [subprocess.run([str(binary), str(case)]).returncode
               for case in range(4)]
    if any(results):
        raise SystemExit(f"E820 map checks failed: {results}")
print("4 E820 map checks passed")
