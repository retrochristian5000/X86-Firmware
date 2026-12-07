#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise both production PCI iterators at the final bus boundary."""
from pathlib import Path
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/hw/pci.c").read_text()
body = src[src.index("int pci_ioconfig_next("):src.index("// Check if PCI is available")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint16_t u16;
#define PCI_HEADER_TYPE 14
#define PCI_VENDOR_ID 0
static int reads, expected_bus, multi;
static unsigned pci_bdf_to_fn(u16 bdf) { return bdf & 7; }
static unsigned pci_ioconfig_readb(u16 bdf, unsigned reg)
{
    assert((bdf >> 8) == expected_bus && reg == PCI_HEADER_TYPE);
    return multi ? 0x80 : 0;
}
static unsigned pci_ioconfig_readw(u16 bdf, unsigned reg)
{
    assert((bdf >> 8) == expected_bus && reg == PCI_VENDOR_ID);
    assert(++reads <= 256);
    return 0x8086;
}
#define pci_config_readb pci_ioconfig_readb
#define pci_config_readw pci_ioconfig_readw
"""
checks = r"""
int main(void)
{
    int (*next[])(int, int) = {pci_ioconfig_next, pci_next};
    for (unsigned i = 0; i < 2; i++)
        for (int bus = 0; bus <= 255; bus += 255)
            for (multi = 0; multi <= 1; multi++) {
                expected_bus = bus;
                reads = 0;
                int start = bus << 8, bdf = start - 1, count = 0;
                while ((bdf = next[i](bdf, bus)) >= 0) {
                    assert(bdf == start + count * (multi ? 1 : 8));
                    assert(++count <= 256);
                }
                assert(count == (multi ? 256 : 32));
                assert(reads == count);
            }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-pci-bus-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("PCI CAM and generic enumeration: bus 00h/FFh boundaries passed")
