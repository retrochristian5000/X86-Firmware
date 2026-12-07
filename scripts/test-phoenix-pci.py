#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Verify actual PCI routing-table extent checks and BIOS32 probe assembly."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
header = (root / "src/std/pirtable.h").read_text().replace(
    '#include "types.h" // u32', '')
program = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define PACKED __attribute__((packed))
""" + header + r"""
int main(void)
{
    assert(sizeof(struct pir_header) == 32);
    assert(sizeof(struct pir_slot) == 16);
    for (unsigned int n = 0; n <= 65535; n++) {
        assert(!!pir_size_valid(n, n) == (n >= 32 && !(n % 16)));
        assert(!pir_size_valid(n, n + 1));
        if (n)
            assert(!pir_size_valid(n, n - 1));
    }
    assert(pir_size_valid(32, 32)); // empty table
    assert(pir_size_valid(144, 144)); // seven entries
    assert(!pir_size_valid(160, 144)); // table grew
    assert(!pir_size_valid(128, 144)); // table shrank
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-phoenix-pci-") as tmp:
    work = Path(tmp)
    source = work / "test.c"
    binary = work / "test"
    source.write_text(program)
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
    obj = work / "probe.o"
    image = work / "probe.bin"
    subprocess.run(["as", "--32", "-o", str(obj),
                    str(root / "scripts/test-pci-routing.S")], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                    "--oformat", "binary", "-o", str(image), str(obj)],
                   check=True)
    data = image.read_bytes()
    assert len(data) == 512 and data[-2:] == b"\x55\xaa"
print("PCI routing extent and BIOS32 probe assembly checks passed")
