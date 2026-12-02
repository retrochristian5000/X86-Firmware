#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise actual CRTC restore code with inactive-port and protection rules."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "vgasrc/stdvga.c").read_text()
layout = source[source.index("struct saveVideoHardware {"):
                source.index("static void\nstdvga_save_hw_state")]
restore = source[source.index("static void\nstdvga_restore_hw_state"):
                 source.index("struct saveDACcolors")]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define PACKED __attribute__((packed))
#define GET_FARVAR(seg, value) ((void)(seg), (value))
#define VGAREG_VGA_CRTC_ADDRESS 0x3d4
#define VGAREG_SEQU_ADDRESS 0x3c4
#define VGAREG_GRDC_ADDRESS 0x3ce
static u8 misc, cr[25];
static unsigned ignored;
static void stdvga_misc_mask(u8 mask, u8 value)
{ misc = (misc & ~mask) | value; }
static void stdvga_crtc_write(u16 port, u8 index, u8 value)
{
    if (port != ((misc & 1) ? 0x3d4 : 0x3b4)) {
        ignored++;
        return;
    }
    if ((cr[0x11] & 0x80) && index <= 7) {
        if (index == 7)
            cr[7] = (cr[7] & ~0x10) | (value & 0x10);
        return;
    }
    cr[index] = value;
}
static void stdvga_sequ_write(u8 i, u8 v) { (void)i; (void)v; }
static void stdvga_attr_write(u8 i, u8 v) { (void)i; (void)v; }
static void stdvga_grdc_write(u8 i, u8 v) { (void)i; (void)v; }
static void stdvga_attrindex_write(u8 v) { (void)v; }
static void outb(u8 v, u16 p) { (void)v; (void)p; }
"""
checks = r"""
int main(void)
{
    for (unsigned current = 0; current < 2; current++) {
        for (unsigned target = 0; target < 2; target++) {
            for (unsigned protect = 0; protect < 2; protect++) {
                struct saveVideoHardware saved = {0};
                misc = 0x66 | current;
                ignored = 0;
                memset(cr, 0, sizeof(cr));
                cr[0x11] = 0x80;
                saved.crtc_addr = target ? 0x3d4 : 0x3b4;
                for (unsigned i = 0; i < 25; i++)
                    saved.crtc_regs[i] = i + 1;
                saved.crtc_regs[0x11] = 0x0e | (protect << 7);
                stdvga_restore_hw_state(0, &saved);
                assert(ignored == 0);
                assert(misc == (0x66 | target));
                assert(!memcmp(cr, saved.crtc_regs, sizeof(cr)));
            }
        }
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="vga-crtc-restore-") as tmp:
    p = Path(tmp)
    (p / "test.c").write_text(stub + layout + restore + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(p / "test.c"), "-o", str(p / "test")], check=True)
    subprocess.run([str(p / "test")], check=True)
print("CRTC restore: eight port and protection cases passed")
