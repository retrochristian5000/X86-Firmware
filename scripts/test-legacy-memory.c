// SPDX-License-Identifier: LGPL-3.0-or-later
// Host-side policy test.  src/types.h rejects LP64 compilers by design, so
// supply its fixed-width types here and build on any host data model.
#include <stddef.h>
#include <stdint.h>
#define __TYPES_H
typedef uint8_t u8;
typedef int8_t s8;
typedef uint16_t u16;
typedef int16_t s16;
typedef uint32_t u32;
typedef int32_t s32;
typedef uint64_t u64;
typedef int64_t s64;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(a[0]))

#include "legacy-memory.h"
#include "fw/shadow-umb.h"
#include "umb-alloc.h"

#define CHECK(expr) do { if (!(expr)) return __LINE__; } while (0)

int main(void)
{
    const struct e820entry ordinary[] = {
        {0, 0xa0000, E820_RAM},
        {0x100000, 0x3f00000, E820_RAM},
    };
    const struct e820entry isa_hole[] = {
        {0x100000, 0xe00000, E820_RAM},
        {0xf00000, 0x100000, E820_RESERVED},
        {0x1000000, 0x3000000, E820_RAM},
    };
    const struct e820entry acpi_hole[] = {
        {0x100000, 0x700000, E820_RAM},
        {0x800000, 0x1000, E820_ACPI},
        {0x801000, 0x7ff000, E820_RAM},
        {0x1000000, 0x1000000, E820_RAM},
        {0x2000000, 0x1000, E820_NVS},
    };
    const struct e820entry at_4g[] = {
        {0x100000, 0x100000000ull, E820_RAM},
    };
    u32 low = legacy_contiguous_ram(ordinary, ARRAY_SIZE(ordinary),
                                    LEGACY_ONE_MIB);
    CHECK(legacy_88_kib(low) == 63 * 1024);
    CHECK(legacy_e801_low_kib(low) == 15 * 1024);
    CHECK(legacy_e801_high_blocks(legacy_contiguous_ram(
        ordinary, ARRAY_SIZE(ordinary), LEGACY_16_MIB)) == 768);
    low = legacy_contiguous_ram(isa_hole, ARRAY_SIZE(isa_hole),
                                LEGACY_ONE_MIB);
    CHECK(legacy_88_kib(low) == 14 * 1024);
    CHECK(legacy_e801_low_kib(low) == 14 * 1024);
    CHECK(legacy_e801_high_blocks(legacy_contiguous_ram(
        isa_hole, ARRAY_SIZE(isa_hole), LEGACY_16_MIB)) == 768);
    CHECK(legacy_contiguous_ram(acpi_hole, ARRAY_SIZE(acpi_hole),
                               LEGACY_ONE_MIB) == 0x700000);
    CHECK(legacy_contiguous_ram(acpi_hole, ARRAY_SIZE(acpi_hole),
                               LEGACY_16_MIB) == 0x1000000);
    CHECK(legacy_contiguous_ram(ordinary, 0, LEGACY_ONE_MIB) == 0);
    CHECK(legacy_contiguous_ram(at_4g, ARRAY_SIZE(at_4g),
                               LEGACY_16_MIB) == 0xff000000u);
    CHECK(legacy_e801_high_blocks(0xff000000u) == 65280);

    // External E820 classifications must never silently become RAM or
    // the internal removal sentinel.
    for (u32 type = E820_RAM; type <= E820_UNUSABLE; type++)
        CHECK(e820_import_type(type) == type);
    CHECK(e820_import_type(E820_SOFT_RESERVED) == E820_SOFT_RESERVED);
    CHECK(e820_import_type(0) == E820_RESERVED);
    CHECK(e820_import_type(6) == E820_RESERVED);
    CHECK(e820_import_type(7) == E820_RESERVED);
    CHECK(e820_import_type(8) == E820_RESERVED);
    CHECK(e820_import_type(0xffffffffu) == E820_RESERVED);
    CHECK(e820_import_type(0xf0000000u) == E820_RESERVED);

    // Every real-mode offset: E820 (20 bytes) and AH=87h (48 bytes).
    for (u32 off = 0; off < 0x10000u; off++) {
        CHECK(legacy_buffer_fits(off, 20) == (off <= 0xffec));
        CHECK(legacy_buffer_fits(off, 48) == (off <= 0xffd0));
    }
    CHECK(!legacy_buffer_fits(0, 0x10001u));
    CHECK(legacy_buffer_fits(0, 0x10000u));
    CHECK(!legacy_buffer_fits(1, 0x10000u));

    // Exercise conversion rounding and limits without relying on MIN.
    CHECK(legacy_88_kib(0) == 0);
    CHECK(legacy_88_kib(1023) == 0);
    CHECK(legacy_88_kib(1024) == 1);
    CHECK(legacy_88_kib(63u * 1024 * 1024 - 1) == 63 * 1024 - 1);
    CHECK(legacy_88_kib(0xffffffffu) == 63 * 1024);
    CHECK(legacy_e801_low_kib(0) == 0);
    CHECK(legacy_e801_low_kib(15u * 1024 * 1024 - 1) == 15 * 1024 - 1);
    CHECK(legacy_e801_low_kib(0xffffffffu) == 15 * 1024);
    CHECK(legacy_e801_high_blocks(0) == 0);
    CHECK(legacy_e801_high_blocks(65535) == 0);
    CHECK(legacy_e801_high_blocks(65536) == 1);
    CHECK(legacy_e801_high_blocks(0xffffffffu) == 0xffff);
    CHECK(legacy_88_os2_kib(0x7f00000, 0x7000000, 0) == 64512);
    CHECK(legacy_88_os2_kib(0x7f00000, 0x7000000, 1) == 15360);
    CHECK(legacy_88_os2_kib(0x3f00000, 0x3000000, 1) == 64512);
    CHECK(legacy_88_os2_kib(0x3ffffff, 0x300ffff, 1) == 64512);
    CHECK(legacy_88_os2_kib(0x4000000, 0x3010000, 1) == 15360);
    CHECK(legacy_88_os2_kib(0xe00000, 0x7000000, 1) == 14336);
    CHECK(legacy_88_os2_kib(0, 0x7000000, 1) == 0);

    // Reclaim relocated init bytes, but never touch resident BIOS code.
    CHECK(umb_rom_window_valid(0xc0000, 0xc0000, 0xe0000, 0xe4000));
    CHECK(umb_rom_window_valid(0xc0000, 0xc8000, 0xe0000, 0xe4000));
    CHECK(umb_rom_window_valid(0xc0000, 0xc0000, 0xc0000, 0xe4000));
    CHECK(!umb_rom_window_valid(0xc0000, 0xbffff, 0xe0000, 0xe4000));
    CHECK(!umb_rom_window_valid(0xc0000, 0xe0001, 0xe0000, 0xe4000));
    CHECK(!umb_rom_window_valid(0xc0000, 0xc0000, 0xbffff, 0xe4000));
    CHECK(!umb_rom_window_valid(0xc0000, 0xc0000, 0xe4001, 0xe4000));
    CHECK(!umb_rom_window_valid(0xc0000, 0xc0000, 0xffffffffu, 0xe4000));

    // Initial and mixed shadow states, including a partial first block.
    u8 pam[7] = {0};
    CHECK(shadow_copy_mask(pam, 0xf0000, 0x100000) == 0xf000);
    CHECK(shadow_copy_mask(pam, 0xe0000, 0x100000) == 0xff00);
    CHECK(shadow_copy_mask(pam, 0xc0000, 0x100000) == 0xffff);
    pam[0] = 0x10;
    CHECK(shadow_copy_mask(pam, 0xe0100, 0x100000) == 0x0f00);
    pam[5] = 0x13;
    CHECK(shadow_copy_mask(pam, 0xe0100, 0x100000) == 0x0c00);
    pam[6] = 0x21;
    CHECK(shadow_copy_mask(pam, 0xe0100, 0x100000) == 0x0800);
    pam[6] = 0x31;
    CHECK(shadow_copy_mask(pam, 0xe0100, 0x100000) == 0);
    pam[0] = 0x20;
    CHECK(shadow_copy_mask(pam, 0xf0001, 0x100000) == 0xf000);
    CHECK(shadow_copy_mask(pam, 0xc1000, 0xc4000) == 1);
    CHECK(shadow_copy_mask(pam, 0xc4000, 0xc8000) == 2);

    // Align the reservation marker with the first writable runtime PAM
    // block without stealing resident ROM bytes or moving allocations.
    CHECK(shadow_umb_marker_start(0xce000, 0xe5000, 0xec000,
                                 0xf0000) == 0xe4000);
    CHECK(shadow_umb_marker_start(0xe4800, 0xe5000, 0xec000,
                                 0xf0000) == 0xe5000);
    CHECK(shadow_umb_marker_start(0xce000, 0xe4000, 0xec000,
                                 0xf0000) == 0xe4000);
    CHECK(shadow_umb_marker_start(0xce000, 0xe5000, 0xe5000,
                                 0xf0000) == 0xe5000);
    // Moving to D0000 would overflow the one-byte sector count.
    CHECK(shadow_umb_marker_start(0xc8000, 0xd0800, 0xec000,
                                 0xf0000) == 0xd0800);
    for (u32 base = 0xc0000; base < 0xec000; base += 2048) {
        for (u32 used = 0xc0000; used <= base; used += 2048) {
            u32 marker = shadow_umb_marker_start(used, base, 0xec000,
                                                 0xf0000);
            CHECK(used <= marker && marker <= base);
            CHECK(!(marker & 2047));
            if (marker != base) {
                CHECK(!(marker & (SHADOW_UMB_BLOCK - 1)));
                CHECK(0xf0000 - marker <= 255u * 512u);
                CHECK(shadow_umb_attr(marker, used, base, 0xec000,
                                      1, 0) == SHADOW_READWRITE);
            }
        }
    }

    // Default: unused and ROM blocks read-only; live data writable.
    CHECK(shadow_umb_pam(0xc0000, 0xc6000, 0xe4000, 0xec000,
                         1, 0) == 0x11);
    CHECK(shadow_umb_pam(0xe0000, 0xc6000, 0xe4000, 0xec000,
                         1, 0) == 0x31);
    CHECK(shadow_umb_pam(0xe8000, 0xc6000, 0xe4000, 0xec000,
                         1, 0) == 0x13);
    // Explicit writable UMB policy must not expose ROM or BIOS code.
    CHECK(shadow_umb_pam(0xc0000, 0xc6000, 0xe4000, 0xec000,
                         1, 1) == 0x11);
    CHECK(shadow_umb_pam(0xc8000, 0xc6000, 0xe4000, 0xec000,
                         1, 1) == 0x33);
    CHECK(shadow_umb_pam(0xe8000, 0xc6000, 0xec000, 0xec000,
                         0, 1) == 0x13);
    CHECK(shadow_umb_pam(0xe0000, 0xc6000, 0xe6000, 0xe9000,
                         1, 0) == 0x31);
    CHECK(shadow_umb_pam(0xe8000, 0xc6000, 0xe6000, 0xe9000,
                         1, 0) == 0x13);
    return 0;
}
