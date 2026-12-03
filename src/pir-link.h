// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __PIR_LINK_H
#define __PIR_LINK_H

/* The board rotates zero-based INTx by the root device number minus
 * one. A caller crossing bridges adds each downstream device number
 * to the pin before resolving the root link.
 */
static inline unsigned int
piix_pir_link(unsigned int root_dev, unsigned int pin)
{
    return 0x60 + ((root_dev + pin - 1U) & 3U);
}

/* Slot 1 is the soldered PIIX chipset. The remaining root device
 * numbers use the existing virtual board's expansion-slot numbering.
 */
static inline unsigned int
piix_pir_root_slot(unsigned int dev)
{
    return dev == 1 ? 0 : dev - 1;
}

/* Avoid wrapping a far offset, including the last byte. */
static inline int
pir_offset_fits(unsigned int offset, unsigned int length,
                unsigned int last)
{
    return offset <= last && (!length || length - 1 <= last - offset);
}

#endif
