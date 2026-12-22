#!/usr/bin/env python3
"""Test the actual Cirrus BIOS switchback sequence with modeled VGA ports."""
# SPDX-License-Identifier: LGPL-3.0-or-later

import argparse
from pathlib import Path
import subprocess
import tempfile


parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path,
                    default=Path(__file__).resolve().parents[1]
                    / "vgasrc/clext.c")
source = parser.parse_args().source.read_text()
start = source.index("static void\ncirrus_switch_mode_setregs(")
end = source.index("static void\ncirrus_enable_16k_granularity", start)
functions = source[start:end]

preamble = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
#define VAR16
#define GET_GLOBAL(x) (x)
#define VGAREG_SEQU_ADDRESS 0x3c4
#define VGAREG_GRDC_ADDRESS 0x3ce
#define VGAREG_DAC_STATE 0x3c7
#define VGAREG_DAC_WRITE_ADDRESS 0x3c8
#define MF_NOPALETTE 1
#define MF_LEGACY 2
#define MM_PLANAR 3
#define MM_TEXT 4

struct cirrus_mode_s {
    u16 mode, vesamode;
    struct { u8 memmodel; } info;
    u16 hidden_dac;
    u16 *seq, *graph, *crtc;
};

static u8 seq[256], gr[256], cr[256], attr[32];
static u8 mask, hdr, dac_index, phase;
static unsigned hidden_writes, zero_mask_writes;

static u16 stdvga_get_crtc(void) { return 0x3d4; }
static u8 stdvga_crtc_read(u16 port, u8 index)
{
    assert(port == 0x3d4);
    return cr[index];
}
static void stdvga_sequ_write(u8 index, u8 value)
{
    seq[index] = value;
}
static void stdvga_sequ_mask(u8 index, u8 off, u8 on)
{
    seq[index] = (seq[index] & ~off) | on;
}
static void stdvga_attr_mask(u8 index, u8 off, u8 on)
{
    attr[index] = (attr[index] & ~off) | on;
}
static void stdvga_attrindex_write(u8 index) { assert(index == 0); }
static void outw(u16 val, u16 port)
{
    u8 *reg = port == 0x3c4 ? seq : port == 0x3ce ? gr : cr;
    assert(port == 0x3c4 || port == 0x3ce || port == 0x3d4);
    reg[val & 255] = val >> 8;
}
static u8 inb(u16 port)
{
    assert(port == VGAREG_DAC_STATE || port == VGAREG_DAC_WRITE_ADDRESS);
    if (port == VGAREG_DAC_WRITE_ADDRESS || ((cr[0x27] & 0xfc) == 0xb8))
        phase = 0;
    return port == VGAREG_DAC_WRITE_ADDRESS ? dac_index : 0;
}
static u8 stdvga_pelmask_read(void)
{
    if (++phase == 5) {
        phase = 0;
        return hdr;
    }
    return mask;
}
static void stdvga_pelmask_write(u8 val)
{
    if (phase == 4) {
        hdr = val;
        hidden_writes++;
    } else {
        mask = val;
        zero_mask_writes += val == 0;
    }
    phase = 0;
}
static u8 cirrus_mode_hdr(u8 value, int legacy)
{
    return value == 0xf0 && !legacy ? 0xe0 : value;
}
"""

tables = "\n".join(line for line in source.splitlines()
                   if line.startswith(("static u16 cseq_vga[]",
                                       "static u16 cgraph_vga[]",
                                       "static u16 ccrtc_vga[]")))
a = source.index("static struct cirrus_mode_s mode_switchback")
tables += "\n" + source[a:source.index(";", a) + 1]

tests = r"""
int main(void)
{
    const u8 chips[] = { 0x8c, 0x98, 0xa0, 0xa8, 0xb8, 0xba };
    unsigned checks = 0;
    for (unsigned c = 0; c < sizeof(chips); c++) {
        for (unsigned pending = 0; pending <= 4; pending++) {
            for (unsigned preserve = 0; preserve <= 1; preserve++) {
                memset(seq, 0, sizeof(seq));
                memset(cr, 0, sizeof(cr));
                memset(gr, 0, sizeof(gr));
                cr[0x27] = chips[c];
                seq[7] = 0x17;
                seq[0x12] = 0x87;
                gr[9] = 0x33;
                gr[0x0a] = 0x23;
                gr[0x0b] = 0x21;
                cr[0x1a] = 1;
                cr[0x1b] = 0x11;
                cr[0x1d] = 0x80;
                hdr = 0xe1;
                mask = 0x7f;
                dac_index = 0x42;
                phase = pending;
                hidden_writes = zero_mask_writes = 0;
                assert(!cirrus_switch_mode(&mode_switchback,
                                           preserve ? MF_NOPALETTE : 0));
                assert(seq[7] == 0 && gr[9] == 0 && gr[10] == 0 && gr[11] == 0);
                assert(cr[0x1a] == 0 && cr[0x1b] == 0 && cr[0x1d] == 0);
                if (seq[0x12] != (chips[c] >= 0xb8 ? 4 : 0x84) ||
                    mask != (preserve ? 0x7f : 0xff)) {
                    fprintf(stderr, "chip %#x phase %u preserve %u: SR12 %#x "
                            "mask %#x\n", chips[c], pending, preserve,
                            seq[0x12], mask);
                    assert(0);
                }
                assert(hdr == 0 && phase == 0 && dac_index == 0x42);
                assert(hidden_writes == 1 && zero_mask_writes == 0);
                checks++;
            }
        }
    }
    printf("%u Cirrus legacy VGA handoff cases passed\n", checks);
}
"""

with tempfile.TemporaryDirectory() as work:
    c = Path(work) / "test.c"
    exe = Path(work) / "test"
    c.write_text(preamble + tables + "\n" + functions + "\n" + tests)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
