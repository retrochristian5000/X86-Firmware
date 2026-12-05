// Legacy programmable attribute map policy.
// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __SHADOW_UMB_H
#define __SHADOW_UMB_H

#include "types.h"

#define SHADOW_UMB_BLOCK 0x4000u
#define SHADOW_WRITE_BASE 0xc0000u
#define SHADOW_READONLY  1
#define SHADOW_READWRITE 3

// Return the image blocks still read from PCI/ROM. PAM0 covers four
// 16 KiB blocks; PAM1 through PAM6 cover the other twelve independently.
static inline u16
shadow_copy_mask(const u8 *pam, u32 image_start, u32 image_end)
{
    u16 mask = 0;
    for (unsigned i = 0; i < 16; i++) {
        u32 start = SHADOW_WRITE_BASE + i * SHADOW_UMB_BLOCK;
        u8 attr = i < 12 ? pam[1 + i / 2] >> (4 * (i & 1))
                         : pam[0] >> 4;
        if (!(attr & SHADOW_READONLY) && start < image_end &&
            start + SHADOW_UMB_BLOCK > image_start)
            mask |= 1u << i;
    }
    return mask;
}

// At handoff the runtime marker should cover the entire writable PAM
// block when possible. Move it only into free ROM space, and never
// introduce a length that cannot be represented by the ROM size byte.
// The allocation boundary itself does not move.
static inline u32
shadow_umb_marker_start(u32 rom_end, u32 runtime_start,
                        u32 readonly_start, u32 bios_start)
{
    u32 block = runtime_start & ~(SHADOW_UMB_BLOCK - 1);

    if (runtime_start < readonly_start && readonly_start <= bios_start &&
        block >= SHADOW_WRITE_BASE && block >= rom_end &&
        bios_start - block <= 255u * 512u)
        return block;
    return runtime_start;
}

// Each PAM nibble describes one 16 KiB segment. Preserve writable
// runtime data even if a segment also contains immutable firmware;
// the allocator's dummy option-ROM signature marks that shared area.
static inline u8
shadow_umb_attr(u32 start, u32 rom_end, u32 runtime_start,
                u32 readonly_start, int upper_alloc, int writable_unused)
{
    u32 end = start + SHADOW_UMB_BLOCK;

    if (upper_alloc && runtime_start < readonly_start &&
        start < readonly_start && end > runtime_start)
        return SHADOW_READWRITE;

    // Only wholly unused blocks may become writable by policy.
    if (writable_unused && start >= rom_end && end <= runtime_start &&
        end <= readonly_start)
        return SHADOW_READWRITE;

    return SHADOW_READONLY;
}

static inline u8
shadow_umb_pam(u32 start, u32 rom_end, u32 runtime_start,
               u32 readonly_start, int upper_alloc, int writable_unused)
{
    return shadow_umb_attr(start, rom_end, runtime_start, readonly_start,
                           upper_alloc, writable_unused)
        | (shadow_umb_attr(start + SHADOW_UMB_BLOCK, rom_end, runtime_start,
                           readonly_start, upper_alloc, writable_unused) << 4);
}

#endif
