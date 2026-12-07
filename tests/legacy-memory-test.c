// SPDX-License-Identifier: LGPL-3.0-or-later
// Test the production legacy memory-size projection without guest RAM writes.
#include "../src/legacy-memory.h"

#define CHECK(x) do { if (!(x)) __builtin_trap(); } while (0)
#define M (1U << 20)

int main(void)
{
    static const u32 sizes[] = { 8, 15, 16, 17, 32, 63, 64, 65, 128, 256 };
    for (unsigned int i = 0; i < ARRAY_SIZE(sizes); i++) {
        u32 mib = sizes[i];
        struct e820entry map[] = {
            { 0, 640 * 1024, E820_RAM },
            { 640 * 1024, 384 * 1024, E820_RESERVED },
            { M, (mib - 1) * M, E820_RAM },
        };
        u32 low = legacy_contiguous_ram(map, ARRAY_SIZE(map), M);
        u32 high = legacy_contiguous_ram(map, ARRAY_SIZE(map), 16 * M);
        CHECK(low == (mib - 1) * M);
        CHECK(high == (mib > 16 ? (mib - 16) * M : 0));
        u32 ami = legacy_da88_kib(low);
        CHECK(ami == (mib - 1) * 1024);
        CHECK(((u32)(u8)(ami >> 16) << 16 | (u16)ami) == ami);
        CHECK(legacy_88_kib(low) == (mib < 64 ? mib - 1 : 63) * 1024);
        CHECK(legacy_e801_low_kib(low) == (mib < 16 ? mib - 1 : 15) * 1024);
        CHECK(legacy_e801_high_blocks(high) == (mib > 16 ? mib - 16 : 0) * 16);
    }

    // A classic ISA memory hole must not be included in the low count.
    const struct e820entry hole[] = {
        { M, 14 * M, E820_RAM },
        { 15 * M, M, E820_RESERVED },
        { 16 * M, 48 * M, E820_RAM },
    };
    CHECK(legacy_88_kib(legacy_contiguous_ram(hole, ARRAY_SIZE(hole), M))
          == 14 * 1024);
    CHECK(legacy_e801_low_kib(legacy_contiguous_ram(hole, ARRAY_SIZE(hole), M))
          == 14 * 1024);
    CHECK(legacy_e801_high_blocks(legacy_contiguous_ram(hole, ARRAY_SIZE(hole),
                                                        16 * M)) == 768);

    CHECK(legacy_da88_kib(legacy_contiguous_ram(hole, ARRAY_SIZE(hole), M))
          == 14 * 1024);
    CHECK(legacy_da88_kib(0) == 0);
    CHECK(legacy_da88_kib(1023) == 0);
    CHECK(legacy_da88_kib(0xffffffffu) == 0x3fffff);

    // Final firmware reservations must stop the contiguous high count.
    const struct e820entry tables[] = {
        { M, 62 * M, E820_RAM },
        { 63 * M, M, E820_ACPI },
        { 64 * M, 64 * M, E820_RAM },
    };
    CHECK(legacy_88_kib(legacy_contiguous_ram(tables, ARRAY_SIZE(tables), M))
          == 62 * 1024);
    CHECK(legacy_e801_high_blocks(legacy_contiguous_ram(tables,
          ARRAY_SIZE(tables), 16 * M)) == 47 * 16);

    CHECK(legacy_da88_kib(legacy_contiguous_ram(tables, ARRAY_SIZE(tables), M))
          == 62 * 1024);

    CHECK(legacy_buffer_fits(0xffec, 20));
    CHECK(!legacy_buffer_fits(0xffed, 20));
    return 0;
}
