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

/* The integrated PIIX3 UHCI INTD signal is wired directly to PIRQD. */
static inline unsigned int
piix_pir_link_router(unsigned int dev, unsigned int pin, int router)
{
    return router && pin == 3 ? 0x63 : piix_pir_link(dev, pin);
}

/* Slot 1 is the soldered PIIX chipset. The remaining root device
 * numbers use the existing virtual board's expansion-slot numbering.
 */
static inline unsigned int
piix_pir_root_slot(unsigned int dev)
{
    return dev == 1 ? 0 : dev - 1;
}

/* VS440FX TPS table 11. Slot numbers 1-4 are virtual labels in
 * ascending device order, not verified chassis silkscreen numbers. */
#define VS440FX_LAYOUT_FILE "etc/vs440fx-pci-layout"
static inline int
vs440fx_pir_slot(unsigned int dev)
{
    switch (dev) {
    case 0x07: return 0;
    case 0x0b: return 1;
    case 0x0f: return 2;
    case 0x11: return 3;
    case 0x13: return 4;
    default: return -1;
    }
}

static inline int
piix_layout_router(unsigned int bdf, int vs440fx)
{
    return bdf == (vs440fx ? 0x38 : 0x08);
}

/* Avoid wrapping a far offset, including the last byte. */
static inline int
pir_offset_fits(unsigned int offset, unsigned int length,
                unsigned int last)
{
    return offset <= last && (!length || length - 1 <= last - offset);
}

#endif
