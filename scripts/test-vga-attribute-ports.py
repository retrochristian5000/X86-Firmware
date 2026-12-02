#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the actual attribute access routines with a VGA latch model."""

from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'vgasrc/stdvgaio.c').read_text()
start = source.index('static void\nstdvga_attr_reset(void)')
end = source.index('\nstruct vbe_palette_entry', start)
header = (ROOT / 'vgasrc/stdvga.h').read_text()
defines = '\n'.join(line for line in header.splitlines()
                    if line.startswith('#define VGAREG_'))

STUB = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
static u8 misc, index_reg, palette[32];
static unsigned data_phase, resets;
static u8 stdvga_misc_read(void) { return misc; }
static u8 inb(u16 port)
{
    if (port == VGAREG_MDA_WRITE_FEATURE_CTL ||
        port == VGAREG_VGA_WRITE_FEATURE_CTL) {
        assert(port == ((misc & 1) ? 0x3da : 0x3ba));
        data_phase = 0;
        resets++;
        return 0;
    }
    if (port == VGAREG_ACTL_ADDRESS)
        return data_phase ? 0 : index_reg;
    assert(port == VGAREG_ACTL_READ_DATA);
    return palette[index_reg & 31];
}
static void outb(u8 value, u16 port)
{
    assert(port == VGAREG_ACTL_ADDRESS);
    if (data_phase)
        palette[index_reg & 31] = value;
    else
        index_reg = value;
    data_phase ^= 1;
}
"""

CHECKS = r"""
int main(void)
{
    for (misc = 0; misc < 2; misc++) {
        index_reg = 0x20;
        data_phase = 1;
        resets = 0;
        stdvga_attr_write(3, 0x12);
        assert(palette[3] == 0x12 && index_reg == 0x20);
        assert(stdvga_attr_read(3) == 0x12 && index_reg == 0x20);
        stdvga_attr_mask(3, 0x02, 0x04);
        assert(palette[3] == 0x14 && index_reg == 0x20);
        assert(stdvga_attrindex_read() == 0x20);
        stdvga_attrindex_write(0);
        assert(index_reg == 0);
        stdvga_attrindex_write(0x20);
        assert(index_reg == 0x20 && data_phase == 1);
        assert(resets == 7);
    }
    return 0;
}
"""

cc = shutil.which('cc') or shutil.which('clang') or shutil.which('gcc')
if not cc:
    raise SystemExit('native C compiler required')
with tempfile.TemporaryDirectory(prefix='seabios-vga-attribute-') as temp:
    program = Path(temp) / 'attr.c'
    binary = Path(temp) / 'attr'
    program.write_text(defines + '\n' + STUB + source[start:end] + CHECKS)
    subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    str(program), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('VGA attribute access: color and monochrome latch checks passed')
