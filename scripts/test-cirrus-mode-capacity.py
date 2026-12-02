#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run Cirrus mode enumeration and bank checks with mocked VGA access."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'vgasrc/clext.c').read_text()
start = source.index('static int\ncirrus_mode_fits(')
end = source.index('\nint\nclext_get_linelength(', start)
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define GET_GLOBAL(x) (x)
#define SET_FARVAR(seg, dst, val) ((void)(seg), (dst) = (val))
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
struct vgamode_s { int width, height, depth; };
struct cirrus_mode_s { u16 mode, vesamode; struct vgamode_s info; };
static struct cirrus_mode_s cirrus_modes[] = {
    {0x5f, 0x101, {640,480,8}},
    {0x68, 0x116, {1024,768,15}},
    {0x75, 0x11a, {1280,1024,16}},
    {0x7b, 0xffff, {1600,1200,8}},
};
static struct vgamode_s legacy;
static u32 VBE_total_memory;
static u16 VBE_win_granularity = 16;
static unsigned writes, reg, value;
static int stdvga_minimum_linelength(struct vgamode_s *m)
{ return m->width * ((m->depth + 7) / 8); }
static int is_cirrus_mode(struct vgamode_s *m)
{
    for (unsigned i = 0; i < ARRAY_SIZE(cirrus_modes); i++)
        if (m == &cirrus_modes[i].info) return 1;
    return 0;
}
static struct vgamode_s *stdvga_find_mode(int m)
{ return m == 3 ? &legacy : NULL; }
static void stdvga_list_modes(u16 seg, u16 *dest, u16 *last)
{ (void)seg; if (dest < last) *dest = 0xffff; }
static int stdvga_grdc_read(int r) { return r; }
static void stdvga_grdc_write(int r, int v)
{ writes++; reg = r; value = v; }
"""
checks = r"""
static void check(u32 memory, int mid, int large)
{
    VBE_total_memory = memory;
    u16 modes[8] = {0};
    assert(clext_find_mode(3) == &legacy);
    assert(clext_find_mode(0xffff) == NULL);
    struct vgamode_s *small = clext_find_mode(0x101);
    assert(small);
    assert(!!clext_find_mode(0x116) == mid);
    assert(!!clext_find_mode(0x68) == mid);
    assert(!!clext_find_mode(0x11a) == large);
    clext_list_modes(0, modes, modes + ARRAY_SIZE(modes));
    assert(modes[0] == 0x101);
    assert(modes[1] == (mid ? 0x116 : 0xffff));
    if (mid) assert(modes[2] == (large ? 0x11a : 0xffff));
    if (large) assert(modes[3] == 0xffff);
    int bank = memory / (16 * 1024) - 1;
    writes = 0;
    assert(clext_set_window(small, 0, bank) == 0);
    assert(writes == 1 && reg == 9 && value == (unsigned)bank);
    assert(clext_set_window(small, 0, bank + 1) == -1);
    assert(clext_set_window(small, 0, -1) == -1);
    assert(clext_set_window(small, 2, 0) == -1);
    assert(writes == 1);
}
int main(void)
{
    check(1024 * 1024, 0, 0);
    check(2 * 1024 * 1024, 1, 0);
    check(4 * 1024 * 1024, 1, 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix='cirrus-capacity-') as tmp:
    path = Path(tmp)
    (path / 'test.c').write_text(stub + source[start:end] + checks)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', str(path / 'test.c'),
                    '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('Cirrus 1/2/4 MiB mode and bank checks passed')
