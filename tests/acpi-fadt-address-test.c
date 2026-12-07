// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../src/fw/acpi-fadt-address.h"

int main(void)
{
    unsigned char table[148] = {0};
    unsigned int old = 0x12345678;
    for (unsigned int offset = 132; offset <= 140; offset += 8) {
        unsigned char *p = table + offset;
        p[0] = 0x34;
        p[1] = 0x12;
        p[2] = 0xab;
        p[3] = 0x01;
        for (unsigned int len = 0; len < offset + 8; len++)
            assert(acpi_fadt_address(table, len, 3, offset, old) == old);
        assert(acpi_fadt_address(table, offset + 8, 3, offset, old) == 0x01ab1234);
        assert(acpi_fadt_address(table, sizeof(table), 1, offset, old) == old);
        assert(acpi_fadt_address(table, sizeof(table), 1, offset, 0) == 0);
        assert(acpi_fadt_address(table, offset + 8, 3, offset, 0) == 0x01ab1234);
        p[4] = 1;
        assert(acpi_fadt_address(table, offset + 8, 3, offset, old) == old);
        p[4] = 0;
        p[0] = p[1] = p[2] = p[3] = 0;
        assert(acpi_fadt_address(table, offset + 8, 3, offset, old) == old);
    }
    assert(acpi_reset_address_valid(0, 0xffffffffULL));
    assert(!acpi_reset_address_valid(0, 0x100000000ULL));
    assert(!acpi_reset_address_valid(0, 0));
    assert(acpi_reset_address_valid(1, 0xcf9));
    assert(!acpi_reset_address_valid(1, 0x10cf9));
    assert(acpi_reset_address_valid(2, 0x001f00070fffULL));
    assert(!acpi_reset_address_valid(2, 0x002000000000ULL));
    assert(!acpi_reset_address_valid(2, 0x000100080000ULL));
    assert(!acpi_reset_address_valid(2, 0x1000));
    assert(!acpi_reset_address_valid(2, 0x1000000000000ULL));
    assert(!acpi_reset_address_valid(3, 1));
    assert(acpi_facs_address_valid(0x100000, 64));
    assert(!acpi_facs_address_valid(0x100001, 64));
    assert(!acpi_facs_address_valid(0, 64));
    assert(!acpi_facs_address_valid(0x100000, 63));
    assert(acpi_facs_length_valid(64, 64));
    assert(acpi_facs_length_valid(128, 128));
    assert(!acpi_facs_length_valid(63, 128));
    assert(!acpi_facs_length_valid(128, 64));
    assert(acpi_real_wake_valid(0x12345));
    assert(acpi_real_wake_valid(0xfffff));
    assert(!acpi_real_wake_valid(0));
    assert(!acpi_real_wake_valid(0x100000));
    assert(!acpi_real_wake_valid(0xffffffffU));
    return 0;
}
