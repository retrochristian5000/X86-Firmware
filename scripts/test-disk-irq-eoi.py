#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Run the actual BIOS disk IRQ handlers against an 8259A ISR model."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]

def handler(path, name):
    text = (root / path).read_text()
    start = text.index("void VISIBLE16\n" + name + "(void)")
    return text[start:text.index("\n}", start) + 2]

program = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define __X86_H
#define CONFIG_HARDWARE_IRQ hardware
#define CONFIG_FLOPPY 1
#define VISIBLE16
#define debug_isr(...) ((void)0)
#define FRS_IRQ 0x80
#define GET_BDA(x) x
#define SET_BDA(x,v) ((x)=(v))
#define BIOS_POST_DISK 0
#define BIOS_POST_DISKETTE 1
struct segoff_s;
static int hardware = 1;
static u8 disk_interrupt_flag, floppy_recalibration_status;
static u8 master, slave, slave_select;
static unsigned posts, eois;
static void bios_device_post(u8 type)
{
    assert(type == 0 ? disk_interrupt_flag == 0xff :
                       (floppy_recalibration_status & FRS_IRQ));
    posts++;
}
static void outb(u8 value, u16 port)
{
    u8 *isr = port == 0xa0 ? &slave : &master;
    assert(port == 0xa0 || port == 0x20);
    if (value == 0x0b || value == 0x0a) {
        assert(port == 0xa0);
        slave_select = value;
        return;
    }
    eois++;
    if (value == 0x20) {
        // Non-specific EOI resets highest priority in-service bit.
        *isr &= *isr - 1;
    } else {
        assert((value & 0xf8) == 0x60);
        *isr &= ~(1u << (value & 7));
    }
}
static __attribute__((unused)) u8 inb(u16 port)
{
    assert(port == 0xa0 && slave_select == 0x0b);
    return slave;
}
#include "hw/pic.h"
""" + handler("src/disk.c", "handle_76") + "\n" + handler(
    "src/hw/floppy.c", "handle_0e") + "\n" + handler(
    "src/hw/pic.c", "handle_irq2_compat") + r"""
int main(void)
{
    for (unsigned m = 0; m < 256; m++) {
        for (unsigned s = 0; s < 256; s++) {
            master = m; slave = s; slave_select = posts = eois = 0;
            disk_interrupt_flag = 0;
            handle_76();
            assert(posts == 1 && disk_interrupt_flag == 0xff);
            assert(master == (s == 0x40 ? (m & ~4u) : m));
            assert(slave == (s & ~0x40u));
            assert(eois == (unsigned)(!!(s & 0x40) + (s == 0x40)));
            assert(slave_select == 0x0a);

            master = m; slave = s; posts = eois = 0;
            floppy_recalibration_status = 0x23;
            handle_0e();
            assert(posts == 1 && floppy_recalibration_status == 0xa3);
            assert(master == (m & ~0x40u) && slave == s && eois == 1);

            master = m; slave = s; eois = 0;
            handle_irq2_compat();
            assert(slave == s && master == (s ? m : (m & ~4u)));
            assert(eois == !s && slave_select == 0x0a);
        }
    }
    // Known slave IRQ acknowledgment and legacy nonspecific EOI both
    // retain the cascade while any other slave ISR bit remains set.
    for (unsigned s = 0; s < 256; s++) {
        for (unsigned irq = 8; irq < 16; irq++) {
            slave = s; master = 0xff; eois = 0;
            pic_eoi_irq(irq);
            assert(slave == (s & ~(1u << (irq - 8))));
            assert(master == (slave ? 0xff : 0xfb));
            assert(eois == 1u + !slave);
        }
        master = 0xff; slave = s; eois = 0;
        pic_eoi2();
        assert(slave == (s & (s - 1)));
        assert(master == (slave ? 0xff : 0xfb));
        assert(eois == 1u + !slave);
    }
    hardware = 0;
    master = slave = 0xff; posts = eois = slave_select = 0;
    handle_76(); handle_0e(); handle_irq2_compat();
    assert(posts == 2 && eois == 0 && slave_select == 0);
    assert(master == 0xff && slave == 0xff);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-disk-eoi-") as tmp:
    p = Path(tmp)
    (p / "autoconf.h").write_text("")
    (p / "test.c").write_text(program)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c99", "-Wall", "-Wextra",
                    "-Werror", "-I" + str(root / "src"), "-I" + tmp,
                    str(p / "test.c"), "-o", str(p / "test")], check=True)
    subprocess.run([str(p / "test")], check=True)
print("131072 BIOS disk bitmap, 65536 IRQ2 and 2304 nested cascade EOI cases passed")
