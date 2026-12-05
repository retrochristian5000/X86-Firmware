#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify the actual VGA DAC state save/restore routines and buffer layout."""

from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "vgasrc/stdvga.c").read_text()
routines = source[source.index("struct saveDACcolors {"):
                  source.index("int\nstdvga_save_restore")]
stub = r"""
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define PACKED __attribute__((packed))
#define GET_FARVAR(seg, value) ((void)(seg), (value))
#define SET_FARVAR(seg, field, value) ((void)(seg), (field) = (value))
#define VGAREG_DAC_STATE 0x3c7
#define VGAREG_DAC_WRITE_ADDRESS 0x3c8
static u8 palette[768], mask, pixel_addr, color_select;
static u8 inb(u16 port)
{
    assert(port == VGAREG_DAC_STATE || port == VGAREG_DAC_WRITE_ADDRESS);
    return port == VGAREG_DAC_STATE ? 0 : pixel_addr;
}
static void outb(u8 value, u16 port)
{
    assert(port == VGAREG_DAC_WRITE_ADDRESS);
    pixel_addr = value;
}
static u8 stdvga_pelmask_read(void) { return mask; }
static void stdvga_pelmask_write(u8 value) { mask = value; }
static u8 stdvga_attr_read(u8 index)
{
    assert(index == 0x14);
    return color_select;
}
static void stdvga_attr_write(u8 index, u8 value)
{
    assert(index == 0x14);
    color_select = value & 15;
}
static void stdvga_dac_read_many(u16 seg, u8 *data, u8 start, int count)
{
    (void)seg;
    assert(start == 0 && count == 256);
    memcpy(data, palette, sizeof(palette));
}
static void stdvga_dac_write_many(u16 seg, u8 *data, u8 start, int count)
{
    (void)seg;
    assert(start == 0 && count == 256);
    memcpy(palette, data, sizeof(palette));
    pixel_addr = 0;
}
"""
checks = r"""
int main(void)
{
    struct saveDACcolors saved;
    assert(sizeof(saved) == 0x304);
    assert(offsetof(struct saveDACcolors, color_select) == 0x303);
    for (unsigned page = 0; page < 16; page++) {
        color_select = page;
        pixel_addr = 0x37;
        mask = 0x7f;
        for (unsigned i = 0; i < sizeof(palette); i++)
            palette[i] = (i + page) & 63;
        stdvga_save_dac_state(0, &saved);
        assert(saved.color_select == page);
        color_select = page ^ 15;
        pixel_addr = 0;
        mask = 0xff;
        memset(palette, 0, sizeof(palette));
        stdvga_restore_dac_state(0, &saved);
        assert(color_select == page);
        assert(pixel_addr == 0x37 && mask == 0x7f);
        assert(!memcmp(palette, saved.dac, sizeof(palette)));
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="vga-dac-restore-") as tmp:
    p = Path(tmp)
    (p / "test.c").write_text(stub + routines + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(p / "test.c"), "-o", str(p / "test")], check=True)
    subprocess.run([str(p / "test")], check=True)
print("VGA DAC restore: all 16 color-select values passed")
