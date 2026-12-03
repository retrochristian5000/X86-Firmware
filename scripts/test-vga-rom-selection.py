#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise VGA enumeration and resume using the actual firmware routines."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'src/optionroms.c').read_text()
start = source.index('void\nvgarom_setup(void)')
end = source.index('\n}', source.index('void\ns3_resume_vga(void)', start)) + 2
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint16_t u16;
typedef uint32_t u32;
struct pci_device { u16 bdf, vendor, device; };
struct rom_header { unsigned char size; };
static struct pci_device cards[] = {{0x18,0x1013,0xb8},{0x28,0x1013,0xb8}};
static unsigned calls, fallback, resumed, file_calls;
static int file_has_rom, pci_init_failed;
static int first_has_rom, second_has_rom;
static unsigned char area[2048];
static struct rom_header *VgaROM;
static u16 VgaROMBDF;
static int EnforceChecksum, S3ResumeVga, RunPCIroms, ScreenAndDebug;
static u32 end_address;
#define CONFIG_OPTIONROMS 1
#define CONFIG_QEMU 1
#define BUILD_ROM_START ((uintptr_t)area)
#define BUILD_BIOS_ADDR (BUILD_ROM_START + sizeof(area))
#define foreachpci(p) for (p = cards; p < cards + 2; p++)
#define dprintf(...) ((void)0)
static int romfile_loadint(const char *name, int value) { (void)name; return value; }
static uintptr_t rom_get_max(void) { return BUILD_BIOS_ADDR; }
static u32 rom_get_last(void) { return end_address; }
static void rom_reserve(int size) { assert(size == 0); }
static int is_pci_vga(struct pci_device *p) { (void)p; return 1; }
static void vgahook_setup(struct pci_device *p) { (void)p; }
static int init_pcirom(struct pci_device *p, int vga, void *sources)
{
    assert(vga && !sources);
    calls++;
    if (!(p == cards ? first_has_rom : second_has_rom))
        return 0;
    if (pci_init_failed)
        return 1;
    VgaROM = (void*)area;
    VgaROM->size = 1;
    VgaROMBDF = p->bdf;
    end_address += 512;
    return 1;
}
static void try_setup_display_other(void) { fallback++; }
static void run_file_roms(const char *prefix, int vga, void *sources)
{
    assert(!strcmp(prefix, "vgaroms/") && vga && !sources);
    file_calls++;
    if (file_has_rom) {
        ((struct rom_header *)area)->size = 1;
        end_address += 512;
    }
}
static int is_valid_rom(struct rom_header *rom, uintptr_t size)
{ (void)size; return rom && rom->size; }
static void callrom(struct rom_header *rom, u16 bdf)
{ assert(rom == VgaROM); resumed = bdf; }
"""
checks = r"""
static void check(int first, int second, int failed, int file,
                  unsigned expected, unsigned bdf)
{
    calls = fallback = resumed = file_calls = 0;
    end_address = (uintptr_t)area;
    pci_init_failed = failed;
    file_has_rom = file;
    VgaROM = NULL;
    VgaROMBDF = 0;
    first_has_rom = first;
    second_has_rom = second;
    vgarom_setup();
    assert(calls == expected);
    assert(fallback == (!first && !second));
    assert(file_calls == (!first && !second));
    assert(!!VgaROM == ((!failed && (first || second)) ||
                        (!first && !second && file)));
    s3_resume_vga();
    assert(resumed == bdf);
}
int main(void)
{
    check(1,1,0,1,1,0x18);
    check(0,1,0,1,2,0x28);
    check(1,1,1,1,1,0);
    check(0,0,0,1,2,0);
    check(0,0,0,0,2,0);
    return 0;
}
"""
# Use low addresses to model the 32-bit firmware's pointer casts.
with tempfile.TemporaryDirectory(prefix='vga-selection-') as tmp:
    path = Path(tmp)
    (path / 'test.c').write_text(stub + source[start:end] + checks)
    subprocess.run(['cc', '-std=gnu11', '-fno-pie', '-no-pie',
                    '-Wno-pointer-to-int-cast', '-Wno-int-to-pointer-cast',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('VGA candidate order and resume BDF passed')
