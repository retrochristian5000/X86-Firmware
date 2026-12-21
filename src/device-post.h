// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __DEVICE_POST_H
#define __DEVICE_POST_H

#include "bregs.h"
#include "stacks.h"
#include "string.h" // memset

#define BIOS_POST_DISK     0x00
#define BIOS_POST_DISKETTE 0x01

// Invoke the current guest INT 15h vector, not the internal BIOS handler.
// Keep IF clear on entry from the hardware ISR and ignore hook return
// registers: the device completion flag and PIC EOI remain BIOS-owned.
static inline void
bios_device_post(u8 type)
{
    // Not "= { }": GCC clears that with "rep stosb" through %es, which
    // still holds the BDA segment from the interrupt handler.
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.ah = 0x91;
    br.al = type;
    call16_int(0x15, &br);
}

#endif
