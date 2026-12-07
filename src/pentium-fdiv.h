// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __PENTIUM_FDIV_H
#define __PENTIUM_FDIV_H

// 32-bit protected-mode FNSAVE format (also 108 bytes in 64-bit mode).
static inline u64 pentium_fdiv_sample(void)
{
    u8 state[108];
    const u32 numerator = 4195835, denominator = 3145727;
    const u16 control = 0x027f; // 53-bit precision, nearest, masked exceptions
    u64 result;

    asm volatile("fnsave %0\n\t"
                 "fwait\n\t"
                 "fldcw %2\n\t"
                 "fildl %3\n\t"
                 "fidivl %4\n\t"
                 "fstpl %1\n\t"
                 "fnclex\n\t"
                 "frstor %0"
                 : "=&m"(state), "=&m"(result)
                 : "m"(control), "m"(numerator), "m"(denominator)
                 : "memory");
    return result;
}

static inline int pentium_fdiv_correct(u64 result)
{
    return result == 0x3ff557541c7c6b43ULL;
}

#endif
