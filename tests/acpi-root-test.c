// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../src/fw/acpi-root.h"

int main(void)
{
    const unsigned int base = 0x100000, size = 128;
    assert(acpi_table_remaining(base, size, base) == 128);
    assert(acpi_table_remaining(base, size, base + 92) == 36);
    assert(acpi_table_remaining(base, size, base + 127) == 1);
    assert(!acpi_table_remaining(base, size, base - 1));
    assert(!acpi_table_remaining(base, size, base + size));
    assert(!acpi_table_remaining(base, size, 0x100100000ULL));
    assert(!acpi_table_remaining(base, size, 0));
    assert(acpi_table_remaining(0, 0, 0x100000) == 0xfff00000U);
    assert(acpi_table_remaining(0xfffffff0U, 64, 0xfffffff0U) == 16);
    for (unsigned int length = 0; length <= 129; length++) {
        assert(acpi_table_length_valid(length, 128)
               == (length >= 36 && length <= 128));
    }
    assert(!acpi_table_length_valid(36, 35));
    assert(!acpi_table_length_valid(0x80000000U, 0xffffffffU));
    for (unsigned int length = 0; length <= 128; length++) {
        for (unsigned int width = 4; width <= 8; width += 4) {
            int count = length >= 36 && !((length - 36) % width)
                ? (int)((length - 36) / width) : -1;
            assert(acpi_root_count(length, width) == count);
        }
    }
    assert(acpi_root_count(36, 0) == -1);
    assert(acpi_root_count(36, 2) == -1);
    assert(acpi_root_count(0xffffffffU, 8) == -1);
    unsigned char entries[16] = { 0x78, 0x56, 0x34, 0x12 };
    assert(acpi_root_address(entries, 4) == 0x12345678U);
    assert(acpi_root_address(entries, 8) == 0x12345678U);
    for (unsigned int i = 4; i < 8; i++) {
        entries[i] = 1;
        assert(!acpi_root_address(entries, 8));
        assert(acpi_root_address(entries, 4) == 0x12345678U);
        entries[i] = 0;
    }
    assert(!acpi_root_address(entries + 8, 8));
    assert(!acpi_root_address(entries, 2));
    return 0;
}
