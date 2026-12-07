#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise real Cirrus VBE/PM dispatch and GRE access with mocked I/O."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
clext = (root / "vgasrc/clext.c").read_text()
vbe = (root / "vgasrc/vbe.c").read_text()
body = clext[clext.index("int\nclext_dpms("):
             clext.index("int\nclext_save_restore(")]
body += vbe[vbe.index("static void\nvbe_104f10("):
            vbe.index("static void\nvbe_104f15(")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_VGA_PCI 1
#define CONFIG_VGA_CIRRUS 1
#define GET_GLOBAL(x) (x)
#define PCI_VENDOR_ID 0
#define PCI_DEVICE_ID 2
#define PCI_VENDOR_ID_CIRRUS 0x1013
#define PCI_DEVICE_ID_CIRRUS_5446 0xb8
#define PCI_BASE_ADDRESS_0 0x10
#define VGAREG_SEQU_ADDRESS 0x3c4
#define VGAREG_GRDC_ADDRESS 0x3ce
#define BF_PM_MASK 0xf
#define GET_BDA_EXT(x) (x)
#define MASK_BDA_EXT(x, off, on) ((x) = ((x) & ~(off)) | (on))
static int VgaBDF = 32;
static u16 vendor = 0x1013, device = 0xb8;
static u32 bar = 0xe0000000;
static u8 flags = 0xa0, gre, lock = 0xf, chip = 0xb8;
static u8 seqidx = 7, gridx = 5, cridx = 1;
static unsigned writes;
static int ignore_write;
struct bregs { union { u16 bx; struct { u8 bl, bh; }; }; u16 ax; };
static u16 pci_config_readw(int bdf, int reg)
{
    assert(bdf == 32);
    return reg == PCI_VENDOR_ID ? vendor : device;
}
static u32 pci_config_readl(int bdf, int reg)
{
    assert(bdf == 32 && reg == PCI_BASE_ADDRESS_0);
    return bar;
}
static u16 stdvga_get_crtc(void) { return 0x3d4; }
static u8 inb(u16 port)
{
    if (port == 0x3c4) return seqidx;
    if (port == 0x3ce) return gridx;
    assert(port == 0x3d4); return cridx;
}
static void outb(u8 val, u16 port)
{
    if (port == 0x3c4) seqidx = val;
    else if (port == 0x3ce) gridx = val;
    else { assert(port == 0x3d4); cridx = val; }
}
static u8 stdvga_sequ_read(u8 reg)
{ assert(reg == 6); seqidx = reg; return lock; }
static void stdvga_sequ_write(u8 reg, u8 val)
{ assert(reg == 6); seqidx = reg; lock = val; }
static u8 stdvga_crtc_read(u16 port, u8 reg)
{ assert(port == 0x3d4 && reg == 0x27); cridx = reg; return chip; }
static u8 stdvga_grdc_read(u8 reg)
{ assert(reg == 0xe && lock == 0x12); gridx = reg; return gre; }
static void stdvga_grdc_write(u8 reg, u8 val)
{
    assert(reg == 0xe && lock == 0x12);
    gridx = reg; writes++;
    if (!ignore_write) gre = val;
}
"""
checks = r"""
static struct bregs call(u8 sub, u8 state, u16 expected)
{
    struct bregs r = {.bl = sub, .bh = state};
    vbe_104f10(&r);
    assert(r.ax == expected);
    assert(seqidx == 7 && gridx == 5 && cridx == 1 && lock == 0xf);
    return r;
}
int main(void)
{
    const u8 states[] = {0, 1, 2, 4};
    const u8 sync[] = {0, 2, 4, 6};
    assert(call(0, 0, 0x004f).bx == 0x0710 && !writes);
    for (unsigned i = 0; i < 4; i++) {
        gre = 0x18; // system-level state must survive monitor DPMS
        assert(call(1, states[i], 0x004f).bh == states[i]);
        assert(gre == (0x18 | sync[i]));
        assert(call(2, 0, 0x004f).bh == states[i]);
        assert(flags == (0xa0 | states[i]));
    }
    gre = 2; // a driver changed GRE without using BIOS
    assert(call(2, 0, 0x004f).bh == 1 && flags == 0xa1);
    unsigned before = writes;
    for (unsigned i = 0; i < 256; i++) {
        if (i == 0 || i == 1 || i == 2 || i == 4) continue;
        call(1, i, 0x014f);
    }
    call(3, 0, 0x014f);
    assert(writes == before && gre == 2 && flags == 0xa1);
    ignore_write = 1;
    call(1, 4, 0x014f);
    assert(gre == 2 && flags == 0xa1);
    ignore_write = 0;
    before = writes;
    bar |= 8; // older QEMU profile
    call(0, 0, 0x014f);
    call(1, 0, 0x014f);
    bar &= ~8;
    chip = 0xa8;
    call(0, 0, 0x014f);
    chip = 0xb8;
    vendor = 0xffff;
    call(0, 0, 0x014f);
    vendor = 0x1013;
    device = 0xa8;
    call(1, 4, 0x014f);
    device = 0xb8;
    VgaBDF = -1;
    call(0, 0, 0x014f);
    assert(writes == before && gre == 2 && flags == 0xa1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-vbe-dpms-") as tmp:
    path = Path(tmp)
    (path / "test.c").write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
print("Cirrus VBE/PM state, register preservation and rejection checks passed")
