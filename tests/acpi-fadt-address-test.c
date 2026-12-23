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

    // FACS wake vector choice (ACPI 6.5 5.2.10, ACPICA version rule).
    {
        unsigned char facs[64] = {0};
        unsigned int vector = 0;
        facs[12] = 0x30; facs[13] = 0x7e;                   // legacy 7E30h
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_REAL);
        assert(vector == 0x7e30);
        facs[24] = 0x80; facs[25] = 0x7f;                   // X 7F80h
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_REAL);
        assert(vector == 0x7e30);                           // v0: reserved
        facs[32] = 1;
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_FLAT32);
        assert(vector == 0x7f80);
        facs[32] = 3;
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_FLAT32);
        facs[36] = ACPI_FACS_OSPM_64BIT_WAKE;               // Not offered
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_REAL);
        assert(vector == 0x7e30);
        facs[36] = 0;
        facs[28] = 1;                                       // Above 4 GiB
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_REAL);
        facs[24] = facs[25] = 0;                            // X high only
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_REAL);
        facs[28] = 0;
        facs[24] = 0x80; facs[25] = 0x7f; facs[27] = 0xfe;  // X FE007F80h
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_FLAT32);
        assert(vector == 0xfe007f80);
        facs[24] = facs[25] = facs[27] = 0;
        facs[14] = 0x10;                                    // legacy 107E30h
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_NONE);
        facs[12] = facs[13] = facs[14] = 0;
        assert(acpi_facs_wake_select(facs, &vector) == ACPI_WAKE_NONE);
    }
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
