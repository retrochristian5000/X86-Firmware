#ifndef __E820MAP_H
#define __E820MAP_H

#include "types.h" // u64

#define E820_RAM            1
#define E820_RESERVED       2
#define E820_ACPI           3
#define E820_NVS            4
#define E820_UNUSABLE       5
#define E820_SOFT_RESERVED  0xEFFFFFFF

// Preserve the legacy ACPI classifications and QEMU's soft reservation.
// Unknown external types are reserved, never internal hole sentinels.
static inline u32
e820_import_type(u32 type)
{
    switch (type) {
    case E820_RAM:
    case E820_RESERVED:
    case E820_ACPI:
    case E820_NVS:
    case E820_UNUSABLE:
    case E820_SOFT_RESERVED:
        return type;
    default:
        return E820_RESERVED;
    }
}

struct e820entry {
    u64 start;
    u64 size;
    u32 type;
};

void e820_add(u64 start, u64 size, u32 type);
void e820_remove(u64 start, u64 size);
void e820_prepboot(void);
int e820_is_used(u64 start, u64 size);

// e820 map storage
extern struct e820entry e820_list[];
extern int e820_count;

#endif // e820map.h
