// X86 utility functions.
//
// Copyright (C) 2013  Kevin O'Connor <kevin@koconnor.net>
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "x86.h" // __cpuid

void
cpuid(u32 index, u32 *eax, u32 *ebx, u32 *ecx, u32 *edx)
{
    // Check for cpu id
    u32 origflags = save_flags();
    restore_flags(origflags ^ F_ID);
    u32 newflags = save_flags();
    restore_flags(origflags);

    if (((origflags ^ newflags) & F_ID) != F_ID)
        goto unavailable;

    // Check the maximum before ordinary CPU feature queries.
    // Leave other vendor and hypervisor namespaces to their callers.
    u32 root;
    if (index > 0 && index <= 0xff)
        root = 0;
    else if (index > 0x80000000u && index <= 0x800000ffu)
        root = 0x80000000u;
    else {
        __cpuid(index, eax, ebx, ecx, edx);
        return;
    }
    u32 max, b, c, d;
    __cpuid(root, &max, &b, &c, &d);
    if (max >= index && (max & 0xc0000000u) == root) {
        __cpuid(index, eax, ebx, ecx, edx);
        return;
    }

unavailable:
    *eax = *ebx = *ecx = *edx = 0;
}
