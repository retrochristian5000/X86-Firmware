// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include "../src/fw/acpi-fadt-address.h"
#include "../src/apm-softoff.h"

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
    unsigned char regs[220] = {0};
    for (unsigned int offset = 172; offset <= 208; offset += 36) {
        unsigned int bytes = offset == 172 ? 2 : 4;
        unsigned char *p = regs + offset;
        p[0] = 1;
        p[1] = bytes * 8;
        p[3] = bytes == 2 ? 2 : 3;
        p[4] = 0x08;
        p[5] = 0x06;
        assert(acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0, bytes)
               == 0x608);
        assert(acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0xb008, bytes)
               == 0x608);
        assert(acpi_fadt_io_port(regs, sizeof(regs), 1, offset, 0xb008, bytes)
               == 0xb008);
        for (unsigned int len = 0; len < offset + 12; len++)
            assert(acpi_fadt_io_port(regs, len, 3, offset, 0xb008, bytes)
                   == 0xb008);
        p[0] = 0;
        assert(!acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0xb008, bytes));
        p[0] = 1;
        p[2] = 1;
        assert(!acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0, bytes));
        p[2] = 0;
        p[1] = 8;
        assert(!acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0, bytes));
        p[1] = bytes * 8;
        p[3] = 1;
        assert(!acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0, bytes));
        p[3] = 0;
        p[11] = 1;
        assert(!acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0, bytes));
        p[11] = 0;
        p[4] = 0xff;
        p[5] = 0xff;
        assert(!acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0, bytes));
        p[4] = 0;
        p[5] = 0;
        assert(acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0xb008, bytes)
               == 0xb008);
        assert(!acpi_fadt_io_port(regs, sizeof(regs), 3, offset, 0x10000, bytes));
    }
    assert(!apm_softoff_port_valid(0, 0));
    assert(!apm_softoff_port_valid(0xffff, 0));
    assert(!apm_softoff_port_valid(0x10000, 0));
    assert(!apm_softoff_port_valid(0x604, 0xffff));
    assert(apm_softoff_port_valid(0x604, 0));
    assert(apm_softoff_port_valid(0xfffe, 0xfffe));
    for (unsigned int control = 0; control < 0xffff; control++) {
        unsigned int command = apm_qemu_softoff_control(control);
        assert((command & 0x3c00U) == 0x2000U);
        assert((command & ~0x3c00U) == (control & ~0x3c00U));
    }
    return 0;
}
