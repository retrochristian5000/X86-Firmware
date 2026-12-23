// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ACPI_FADT_ADDRESS_H
#define __ACPI_FADT_ADDRESS_H

// Read only a complete extended field, and never truncate a 64-bit address.
// SeaBIOS uses a 32-bit flat address space; retain a usable legacy pointer
// when the extended address is absent or outside that space.
static inline unsigned int
acpi_fadt_address(const unsigned char *table, unsigned int length,
                  unsigned int revision, unsigned int offset,
                  unsigned int legacy)
{
    if (revision <= 1 || offset > length || length - offset < 8)
        return legacy;
    const unsigned char *p = table + offset;
    if (p[4] || p[5] || p[6] || p[7])
        return legacy;
    unsigned int addr = (unsigned int)p[0] | ((unsigned int)p[1] << 8)
        | ((unsigned int)p[2] << 16) | ((unsigned int)p[3] << 24);
    return addr ? addr : legacy;
}

// Select a fixed-register port without truncating an extended GAS address.
// ACPI 6.6 section 5.2.9: prefer the usable extended address.
// A nonzero but unsupported GAS must not be mistaken for a legacy I/O port.
static inline unsigned int
acpi_fadt_io_port(const unsigned char *table, unsigned int length,
                  unsigned int revision, unsigned int offset,
                  unsigned int legacy, unsigned int bytes)
{
    if (bytes != 2 && bytes != 4)
        return 0;
    unsigned int limit = 0x10000U - bytes;
    if (revision > 1 && offset <= length && length - offset >= 12) {
        const unsigned char *p = table + offset;
        unsigned int addr = (unsigned int)p[4] | ((unsigned int)p[5] << 8);
        if (p[6] || p[7] || p[8] || p[9] || p[10] || p[11])
            return 0;
        if (addr) {
            if (p[0] != 1 || p[2] || p[1] < bytes * 8
                || (p[3] && p[3] != (bytes == 2 ? 2 : 3))
                || addr > limit)
                return 0;
            return addr;
        }
    }
    return legacy && legacy <= limit ? legacy : 0;
}

// ACPI 1.0b section 5.2.6: FACS is aligned and at least 64 bytes.
static inline int
acpi_facs_address_valid(unsigned int addr, unsigned int remaining)
{
    return addr && !(addr & 63U) && remaining >= 64;
}

static inline int
acpi_facs_length_valid(unsigned int length, unsigned int remaining)
{
    return length >= 64 && length <= remaining;
}

// SeaBIOS resumes via a real-mode far call, not a 64-bit wake vector.
static inline int
acpi_real_wake_valid(unsigned int vector)
{
    return vector && vector < 0x100000U;
}

#define ACPI_WAKE_NONE   0
#define ACPI_WAKE_REAL   1      // Firmware_Waking_Vector, real mode
#define ACPI_WAKE_FLAT32 2      // X_Firmware_Waking_Vector, flat 32-bit

#define ACPI_FACS_X_WAKE_OFFSET 24
#define ACPI_FACS_VERSION_OFFSET 32
#define ACPI_FACS_OSPM_FLAGS_OFFSET 36
#define ACPI_FACS_OSPM_64BIT_WAKE 0x01

// ACPI 6.5 5.2.10: a non-zero X_Firmware_Waking_Vector supersedes the
// legacy vector. As ACPICA writes it, the field is meaningful only in a
// version >= 1 FACS; version 0 keeps those bytes reserved. SeaBIOS never
// sets 64BIT_WAKE_SUPPORTED_F, so OSPM may not request a 64-bit wake;
// if it does anyway, or the vector is above 4 GiB, use the legacy vector.
// "facs" is a validated FACS of at least 64 bytes. *vector gets the target.
static inline int
acpi_facs_wake_select(const unsigned char *facs, unsigned int *vector)
{
    const unsigned char *x = facs + ACPI_FACS_X_WAKE_OFFSET;
    unsigned int xlo = (unsigned int)x[0] | ((unsigned int)x[1] << 8)
        | ((unsigned int)x[2] << 16) | ((unsigned int)x[3] << 24);
    unsigned int xhi = (unsigned int)x[4] | ((unsigned int)x[5] << 8)
        | ((unsigned int)x[6] << 16) | ((unsigned int)x[7] << 24);
    if (facs[ACPI_FACS_VERSION_OFFSET] >= 1 && (xlo || xhi) && !xhi
        && !(facs[ACPI_FACS_OSPM_FLAGS_OFFSET] & ACPI_FACS_OSPM_64BIT_WAKE)) {
        *vector = xlo;
        return ACPI_WAKE_FLAT32;
    }
    unsigned int legacy = (unsigned int)facs[12] | ((unsigned int)facs[13] << 8)
        | ((unsigned int)facs[14] << 16) | ((unsigned int)facs[15] << 24);
    if (!acpi_real_wake_valid(legacy))
        return ACPI_WAKE_NONE;
    *vector = legacy;
    return ACPI_WAKE_REAL;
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
