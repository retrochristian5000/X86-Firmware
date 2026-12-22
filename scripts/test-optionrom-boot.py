#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the actual resident-ROM boot-vector registration loop."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/optionroms.c").read_text()
start = source.index("    // All option roms found and deployed")
end = source.index("\n}", start)
scan = source[start:end].replace("u32 pos = post_vga", "uintptr_t pos = post_vga")
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
struct rom_header { u8 size; };
struct pnp_data { u16 bev, bcv, nextoffset, productname; u8 type_lo; u16 type_hi; };
static _Alignas(16) unsigned char area[2048];
static unsigned bev_count, bcv_count, legacy_count, legacy, cd_bev_count;
#define OPTION_ROM_ALIGN 2048
#define OPTION_ROM_INITVECTOR 3
#define ALIGN(a,b) (((a)+(b)-1)&~((b)-1))
#define FLATPTR_TO_SEG(p) ((u16)0xc800)
static uintptr_t rom_get_last(void) { return (uintptr_t)area + sizeof(area); }
static int is_valid_rom(struct rom_header *r, uintptr_t n)
{ return r->size && n >= r->size * 512u; }
static struct pnp_data *get_pnp_at(struct rom_header *r, u16 off)
{
    if (!off || off + sizeof(struct pnp_data) > r->size * 512u)
        return NULL;
    return (void *)((u8 *)r + off);
}
static struct pnp_data *get_pnp_rom(struct rom_header *r)
{ return legacy ? NULL : get_pnp_at(r, 32); }
static u16 rom_productname(struct rom_header *r, struct pnp_data *p)
{ (void)r; return p->productname; }
static int getRomPriority(u64 *s, struct rom_header *r, int instance)
{ (void)s; (void)r; return instance + 10; }
static u16 getRomBDF(u64 *s, struct rom_header *r)
{ (void)s; (void)r; return 0x28; }
static void boot_add_bev(u16 seg, u16 ip, u16 desc, int prio, int cdrom)
{
    assert(seg == 0xc800 && ip == 128 && desc == 0 && prio == 10);
    bev_count++;
    cd_bev_count += cdrom;
}
static void boot_add_bcv(u16 seg, u16 ip, u16 desc, int prio)
{
    assert(seg == 0xc800 && ip == 144 && desc == 0 && prio == 11);
    bcv_count++;
}
static void boot_add_bcv_bdf(u16 seg, u16 ip, u16 desc, int prio, u16 bdf)
{
    assert(seg == 0xc800 && ip == 3 && !desc && prio == 10 && bdf == 0x28);
    legacy_count++;
}
static void scan(void)
{
    u64 sources[1] = {0};
    uintptr_t post_vga = (uintptr_t)area;
"""
checks = r"""
}
int main(void)
{
    struct rom_header *rom = (void *)area;
    struct pnp_data *first = (void *)(area + 32);
    struct pnp_data *second = (void *)(area + 64);
    struct pnp_data *third = (void *)(area + 96);
    rom->size = 1;
    first->nextoffset = 64;
    second->bev = 128;
    second->nextoffset = 96;
    third->bcv = 144;
    scan();
    assert(bev_count == 1 && bcv_count == 1 && !legacy_count && !cd_bev_count);
    /* Mass storage (01h), IDE (01h): the BEV boots CDs. */
    second->type_lo = 0x01;
    second->type_hi = 0x0001;
    scan();
    assert(bev_count == 2 && bcv_count == 2 && cd_bev_count == 1);
    second->type_hi = 0x0000;       /* Network controller: not a CD BEV. */
    second->type_lo = 0x02;
    scan();
    assert(bev_count == 3 && cd_bev_count == 1);
    legacy = 1;
    scan();
    assert(bev_count == 3 && bcv_count == 3 && legacy_count == 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    src.write_text(stub + scan + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall",
                    "-Wextra", "-Werror", str(src), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
print("Option ROM boot-vector scan passed")
