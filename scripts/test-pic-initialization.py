#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the real SeaBIOS ICW sequence, CPU interrupt guard and masks."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
pic = (root / "src/hw/pic.c").read_text()
mask = pic[pic.index("void\npic_irqmask_write("):pic.index("void\npic_irqmask_mask(")]
reset = pic[pic.index("void\npic_reset("):pic.index("void\npic_setup(")]
program = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_HARDWARE_IRQ 1
#define PORT_PIC1_CMD 0x20
#define PORT_PIC1_DATA 0x21
#define PORT_PIC2_CMD 0xa0
#define PORT_PIC2_DATA 0xa1
#define PIC_IRQMASK_DEFAULT ((u16)~(1<<2))
static u32 flags;
static unsigned count, saved, restored;
static struct {u16 port; u8 value;} writes[10];
static u32 save_flags(void) { saved++; return flags; }
static void irq_disable(void) { flags &= ~0x200; }
static void restore_flags(u32 value)
{ assert(count==10); flags=value; restored++; }
static void outb(u8 value, u16 port)
{
    assert(!(flags & 0x200)); /* No interrupt at any intermediate ICW. */
    assert(count < 10);
    writes[count].port=port; writes[count++].value=value;
}
""" + mask + reset + r"""
int main(void)
{
    const unsigned ports[]={0x20,0xa0,0x21,0xa1,0x21,0xa1,0x21,0xa1,0x21,0xa1};
    unsigned cases=0;
    for (unsigned i=0;i<2;i++)
    for (unsigned master=0;master<256;master+=8)
    for (unsigned slave=0;slave<256;slave+=8) {
        u32 initial=0x42 | (i?0:0x200);
        flags=initial; count=saved=restored=0;
        pic_reset(master,slave);
        unsigned values[]={0x11,0x11,master,slave,4,2,1,1,0xfb,0xff};
        assert(count==10 && saved==1 && restored==1 && flags==initial);
        for(unsigned j=0;j<10;j++)
            assert(writes[j].port==ports[j] && writes[j].value==values[j]);
        cases++;
    }
    printf("%u PIC initialization and CPU interrupt guard cases passed\n",cases);
}
"""
with tempfile.TemporaryDirectory() as temp:
    source=Path(temp)/"test.c"
    binary=Path(temp)/"test"
    source.write_text(program)
    subprocess.run(["cc","-std=c11",str(source),"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
