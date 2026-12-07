#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check actual PIIX IDE POST configuration writes, without hardware."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/fw/pciinit.c").read_text()
start = src.index("static void piix_ide_setup(")
end = src.index("static void pic_ibm_setup(", start)
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint16_t u16;
typedef uint32_t u32;
#define PCI_DEVICE_ID_INTEL_82371AB 0x7111
#define PCI_BASE_ADDRESS_4 0x20
#define dprintf(...) ((void)0)
struct pci_device { u16 bdf, device; };
static unsigned count, offsets[4], widths[4], values[4];
static void record(u16 bdf, unsigned reg, unsigned val, unsigned width)
{
    assert(bdf == 9 && count < 4);
    offsets[count] = reg;
    widths[count] = width;
    values[count++] = val;
}
static void pci_config_writeb(u16 bdf, unsigned reg, unsigned val)
{
    record(bdf, reg, val, 1);
}
static void pci_config_writew(u16 bdf, unsigned reg, unsigned val)
{
    record(bdf, reg, val, 2);
}
static u32 pci_config_readl(u16 bdf, unsigned reg)
{
    assert(bdf == 9 && reg == PCI_BASE_ADDRESS_4);
    return 0xc001;
}
"""
checks = r"""
int main(void)
{
    struct pci_device p = {9, 0x7010};
    piix_ide_setup(&p, 0);
    assert(count == 2);
    assert(offsets[0] == 0x40 && offsets[1] == 0x42);
    assert(values[0] == 0x8000 && values[1] == 0x8000);
    count = 0;
    p.device = 0x7111;
    piix_ide_setup(&p, 0);
    assert(count == 4);
    assert(offsets[0] == 0x48 && widths[0] == 1 && values[0] == 0);
    assert(offsets[1] == 0x4a && widths[1] == 2 && values[1] == 0);
    assert(offsets[2] == 0x40 && offsets[3] == 0x42);
    assert(values[2] == 0x8000 && values[3] == 0x8000);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-intel-ata-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + src[start:end] + checks)
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("Intel PIIX ATA POST register sequence passed")
