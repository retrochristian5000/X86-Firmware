// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ACPI_FADT_ADDRESS_H
#define __ACPI_FADT_ADDRESS_H

// Read only a complete extended field, and never truncate a 64-bit address.
// SeaBIOS uses a 32-bit flat address space; retain a usable legacy pointer
// when the extended address is absent or outside that space.
static inline unsigned int
acpi_fadt_address(const unsigned char *table, unsigned int length,
                  unsigned int offset, unsigned int legacy)
{
    if (offset > length || length - offset < 8)
        return legacy;
    const unsigned char *p = table + offset;
    if (p[4] || p[5] || p[6] || p[7])
        return legacy;
    unsigned int addr = (unsigned int)p[0] | ((unsigned int)p[1] << 8)
        | ((unsigned int)p[2] << 16) | ((unsigned int)p[3] << 24);
    return addr ? addr : legacy;
}

// The reset implementation writes one byte, using a 32-bit physical
// address, a 16-bit I/O port or a bus-zero PCI configuration address.
static inline int
acpi_reset_address_valid(unsigned int space, unsigned long long addr)
{
    switch (space) {
    case 0: return addr && addr <= 0xffffffffULL;
    case 1: return addr && addr <= 0xffff;
    case 2:
        return !(addr >> 48) && ((addr >> 32) & 0xffff) < 32
            && ((addr >> 16) & 0xffff) < 8 && (addr & 0xffff) < 4096;
    default: return 0;
    }
}

#endif
