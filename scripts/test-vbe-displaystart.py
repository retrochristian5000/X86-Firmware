#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the actual VBE 4F07h dispatcher with mocked VGA registers."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "vgasrc/vbe.c").read_text()
start = source.index("static int\nvbe_wait_display_retrace(")
end = source.index("\nstatic void\nvbe_104f08(", start)
stub = r"""
#include <assert.h>
#include <stdint.h>
#include "clext-address.h"
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_VGA_CIRRUS 1
#define GET_GLOBAL(x) (x)
#define DIV_ROUND_UP(x,y) (((x)+(y)-1)/(y))
struct bregs {
    unsigned char bl, bh;
    u16 ax, cx, dx;
    u32 ecx;
};
struct vgamode_s { int height; };
static struct vgamode_s mode = {480};
static u32 VBE_total_memory = 4 * 1024 * 1024;
static unsigned reads, writes, address;
static int stuck;
static int chip = 0xb8;
static struct vgamode_s *get_current_mode(void) { return &mode; }
static int vga_bpp(struct vgamode_s *m) { return 24; }
static int vgahw_get_linelength(struct vgamode_s *m) { return 2048; }
static int vgahw_minimum_linelength(struct vgamode_s *m) { return 1920; }
static int is_cirrus_mode(struct vgamode_s *m) { return 1; }
static u16 stdvga_get_crtc(void) { return 0x3d4; }
static int stdvga_crtc_read(u16 port, int reg) {
    assert(port == 0x3d4 && reg == 0x27); return chip;
}
static int inb(u16 port) {
    assert(port == 0x3da);
    reads++;
    return stuck ? 8 : (reads == 2 ? 0 : 8);
}
static int vgahw_set_displaystart(struct vgamode_s *m, int val) {
    writes++; address = val; return 0;
}
static int vgahw_get_displaystart(struct vgamode_s *m) { return address; }
"""
checks = r"""
int main(void) {
    struct bregs r = {.bl=0, .cx=4};
    vbe_104f07(&r);
    assert(r.ax==0x004f && address==12 && writes==1 && reads==0);
    r.bl=0x80; r.dx=1; reads=0;
    vbe_104f07(&r);
    assert(r.ax==0x004f && address==2060 && reads==3 && writes==2);
    r.bl=0x82; r.ecx=0x100004; reads=0;
    vbe_104f07(&r);
    assert(r.ax==0x004f && address==0x100004 && reads==3 && writes==3);
    r.ecx=0xffffffff; reads=0;
    vbe_104f07(&r);
    assert(r.ax==0x014f && reads==0 && writes==3);
    r.ecx=0x100004; stuck=1;
    vbe_104f07(&r);
    assert(r.ax==0x014f && reads==262144);
    assert(writes==3 + CONFIG_VGA_CIRRUS_LATCHED_START);
    unsigned before = writes;
    r.bl=2; r.ecx=0x200004; reads=0;
    vbe_104f07(&r);
    if (CONFIG_VGA_CIRRUS_LATCHED_START) {
        assert(r.ax==0x004f && address==0x200004 && writes==before+1);
        before++;
        r.ecx=0xffffffff;
        vbe_104f07(&r);
        assert(r.ax==0x014f && writes==before);
        r.ecx=0x200001;
        vbe_104f07(&r);
        assert(r.ax==0x014f && writes==before);
        chip=0xa8; r.ecx=0x200004;
        vbe_104f07(&r);
        assert(r.ax==0x024f && writes==before);
        chip=0xb8;
    } else {
        assert(r.ax==0x024f && writes==before);
    }
    assert(reads==0);
    for (unsigned bl=0; bl<256; bl++) {
        if (bl==0 || bl==1 || bl==2 || bl==0x80 || bl==0x82) continue;
        r.bl=bl; reads=0;
        vbe_104f07(&r);
        assert(r.ax==((bl>=2 && bl<=6)||bl==0x83 ? 0x024f : 0x014f));
        assert(!reads && writes==before);
    }
    r.bl=0; r.bh=1;
    vbe_104f07(&r);
    assert(r.ax==0x014f && writes==before);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path / "test.c").write_text(stub + source[start:end] + checks)
    for latched in (0, 1):
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-parameter", "-I", str(root / "vgasrc"),
                        f"-DCONFIG_VGA_CIRRUS_LATCHED_START={latched}",
                        str(path / "test.c"), "-o", str(path / "test")], check=True)
        subprocess.run([str(path / "test")], check=True)
print("VBE 4F07h dispatch and retrace checks passed")
