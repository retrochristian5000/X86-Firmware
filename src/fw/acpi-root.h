// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __ACPI_ROOT_H
#define __ACPI_ROOT_H

#define ACPI_SDT_HEADER_SIZE 36U

// Bound the complete read to the loaded blob when its extent is known.
static inline unsigned int
acpi_table_remaining(unsigned int base, unsigned int size,
                     unsigned long long addr)
{
    if (!addr || addr > 0xffffffffULL)
        return 0;
    unsigned int pos = (unsigned int)addr;
    unsigned int remaining = 0xffffffffU - pos + 1;
    if (!size)
        return remaining;
    if (pos < base || pos - base >= size)
        return 0;
    unsigned int available = size - (pos - base);
    return available < remaining ? available : remaining;
}

static inline int
acpi_table_length_valid(unsigned int length, unsigned int remaining)
{
    return length >= ACPI_SDT_HEADER_SIZE && length <= remaining
        && length <= 0x7fffffffU;
}

static inline int
acpi_root_count(unsigned int length, unsigned int width)
{
    if ((width != 4 && width != 8) || length < ACPI_SDT_HEADER_SIZE
        || length > 0x7fffffffU)
        return -1;
    unsigned int payload = length - ACPI_SDT_HEADER_SIZE;
    return payload % width ? -1 : (int)(payload / width);
}

// Entries start at offset 36, so XSDT entries need not be 8-byte aligned.
static inline unsigned int
acpi_root_address(const unsigned char *entry, unsigned int width)
{
    if (width != 4 && width != 8)
        return 0;
    if (width == 8 && (entry[4] || entry[5] || entry[6] || entry[7]))
        return 0;
    return (unsigned int)entry[0] | ((unsigned int)entry[1] << 8)
        | ((unsigned int)entry[2] << 16) | ((unsigned int)entry[3] << 24);
}

#endif
