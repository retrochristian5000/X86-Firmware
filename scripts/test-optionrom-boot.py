#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Execute the actual PnP header parsing and resident-ROM registration code."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/optionroms.c").read_text()
header = (root / "src/std/optionrom.h").read_text()
structs = header[header.index("#define OPTION_ROM_SIGNATURE"):
                 header.index("#define OPTION_ROM_ALIGN")]
helpers = source[source.index("static u32\nrom_image_size("):
                 source.index("// Check the copied image once")]
helpers += source[source.index("static int\nrom_has_range("):
                  source.index("// Check if a valid option rom has a pci struct")]
start = source.index("    // All option roms found and deployed")
scan = source[start:source.index("\n}", start)]
scan = scan.replace("u32 pos = post_vga", "uintptr_t pos = post_vga")
scan = scan.replace("(u32)rom - BUILD_ROM_START", "(uintptr_t)rom - BUILD_ROM_START")
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define PACKED __attribute__((packed))
#define PNP_SIGNATURE 0x506e5024
#define error_printf(...) ((void)0)
static _Alignas(16) unsigned char area[2048];
static u64 flags;
static unsigned bev_count, bcv_count, legacy_count, cd_bev_count;
static u16 last_ax;
#define RS_PCIROM (1ULL<<33)
#define RS_PNP_INIT (1ULL<<34)
#define OPTION_ROM_ALIGN 2048
#define OPTION_ROM_INITVECTOR 3
#define BUILD_ROM_START ((uintptr_t)area)
#define ALIGN(a,b) (((a)+(b)-1)&~((b)-1))
#define FLATPTR_TO_SEG(p) ((u16)0xc800)
static u8 checksum(const void *p, u32 size)
{
    const u8 *bytes = p;
    u8 sum = 0;
    while (size--) sum += *bytes++;
    return sum;
}
"""
posts = r"""
static uintptr_t rom_get_last(void) { return (uintptr_t)area + sizeof(area); }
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
static void boot_add_bcv(u16 seg, u16 ip, u16 desc, int prio, u16 ax)
{
    assert(seg == 0xc800 && !desc);
    if (ip == 3) {
        assert(prio == 10 && ax == 0x28);
        legacy_count++;
    } else {
        assert(ip == 144 && (prio == 10 || prio == 11));
        bcv_count++;
        last_ax = ax;
    }
}
static void scan(void)
{
    u64 sources[1] = {flags};
    uintptr_t post_vga = (uintptr_t)area;
"""
checks = r"""
}
static void seal(struct pnp_data *p)
{
    p->checksum = 0;
    p->checksum = -checksum(p, p->len * 16u);
}
static void head(struct pnp_data *p, u16 next)
{
    memset(p, 0, sizeof(*p));
    p->signature = PNP_SIGNATURE;
    p->revision = 1;
    p->len = 2;
    p->nextoffset = next;
    seal(p);
}
static void clear_counts(void)
{
    bev_count = bcv_count = legacy_count = cd_bev_count = 0;
}
int main(void)
{
    struct rom_header *rom = (void *)area;
    struct pnp_data *first = (void *)(area + 32);
    struct pnp_data *second = (void *)(area + 64);
    struct pnp_data *third = (void *)(area + 96);
    rom->signature = OPTION_ROM_SIGNATURE;
    rom->size = 1;
    rom->pnpoffset = 32;
    head(first, 64); head(second, 96); head(third, 0);
    second->bev = 128;
    second->type_lo = 1; second->type_hi = 1;
    third->bcv = 144;
    seal(second); seal(third);
    flags = RS_PNP_INIT;
    scan();
    assert(bev_count == 1 && bcv_count == 1 && cd_bev_count == 1
           && !legacy_count && last_ax == 4);
    clear_counts();
    flags |= RS_PCIROM;
    scan();
    assert(bev_count == 1 && bcv_count == 1 && last_ax == 0);
    /* Mutable DDIM image checksum does not invalidate sealed PnP headers. */
    assert(checksum(rom, 512) != 0);
    /* Self-loop and longer cycle register nothing, not duplicate BCVs. */
    clear_counts();
    third->nextoffset = 96; seal(third); scan();
    assert(!bev_count && !bcv_count && !legacy_count);
    third->nextoffset = 64; seal(third); scan();
    assert(!bev_count && !bcv_count && !legacy_count);
    /* A non-monotonic but acyclic chain is legal. */
    first->nextoffset = 96; seal(first);
    third->nextoffset = 64; seal(third);
    second->nextoffset = 0; second->bev = 0; seal(second);
    scan(); assert(bcv_count == 1 && !bev_count);
    /* Conflicting vectors are not a valid PnP boot entry. */
    clear_counts();
    third->bev = 128; seal(third); scan();
    assert(!bev_count && !bcv_count);
    third->bev = 0; seal(third);
    /* A valid prefix followed by a corrupt header remains bounded. */
    clear_counts();
    third->checksum++; scan();
    assert(!bcv_count && !legacy_count);
    seal(third);
    /* Invalid PnP header: never call initialized ROM again as legacy. */
    first->checksum++; scan();
    assert(!legacy_count && !bcv_count);
    flags = RS_PCIROM; scan();
    assert(legacy_count == 1);
    seal(first);
    /* Test all lengths at the final 32 bytes of a 512-byte image. */
    struct pnp_data *last = (void *)(area + 480);
    head(last, 0);
    for (unsigned n = 0; n < 256; n++) {
        last->len = n;
        if (n == 2) seal(last);
        assert(!!get_pnp_at(rom, 480) == (n == 2));
    }
    last->len = 2; last->revision = 0; seal(last);
    assert(!get_pnp_at(rom, 480));
    assert(!get_pnp_at(rom, 481) && !get_pnp_at(rom, 0xffff));
    return 0;
}
"""
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    src.write_text(stub + structs + helpers + posts + scan + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-Wall",
                    "-Wextra", "-Werror", "-fsanitize=undefined",
                    str(src), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("Option ROM expansion checksum, length, cycle, DDIM and BCV register tests passed")
