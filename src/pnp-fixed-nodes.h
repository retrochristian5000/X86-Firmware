// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __PNP_FIXED_NODES_H
#define __PNP_FIXED_NODES_H

// fw_cfg: one byte, bits 0-3 correspond to handles 2-5.
#define PNP_CORE_FILE "etc/isa-pnp-core-v1"
#define PNP_CORE_BITS 0x0f
#define PNP_PIC_ALIAS_FILE "etc/piix3-pic-aliases-v1"
#define PNP_PIC_ALIAS_FLAG 0x100
#define PNP_NE2000_FILE "etc/isa-ne2000-fixed-v1"
#define PNP_NE2000_HANDLE 6
#define PNP_SB16_FILE "etc/isa-sb16-fixed-v1"
#define PNP_SB16_HANDLE 7
#define PNP_HANDLE_LIMIT 8

#define PNP_IO(base, len) \
    0x47, 1, (base) & 0xff, (base) >> 8, \
    (base) & 0xff, (base) >> 8, 1, (len)
#define PNP_IRQ(irq) 0x22, (1U << (irq)) & 0xff, (1U << (irq)) >> 8
#define PNP_END_BLOCKS 0x79, 0, 0x79, 0, 0x79, 0
#define PNP_SYSTEM_NODE(size, handle, idhi, idlo, subtype) \
    (size), 0, (handle), 0x41, 0xd0, (idhi), (idlo), \
    0x08, (subtype), 0x01, 0x03, 0

// PNP0000: two cascaded ISA PICs and their ELCRs.
u8 PnpPicNode[] PNP_NODE_STORAGE = {
    PNP_SYSTEM_NODE(45, 2, 0x00, 0x00, 0x00),
    PNP_IO(0x20, 2), PNP_IO(0xa0, 2), PNP_IO(0x4d0, 2),
    PNP_IRQ(2), PNP_END_BLOCKS,
};

// PIIX3 Table 5: eight two-byte pairs per PIC, no A1-set holes.
u8 PnpPicAliasNode[] PNP_NODE_STORAGE = {
    PNP_SYSTEM_NODE(157, 2, 0x00, 0x00, 0x00),
    PNP_IO(0x20, 2), PNP_IO(0x24, 2), PNP_IO(0x28, 2),
    PNP_IO(0x2c, 2), PNP_IO(0x30, 2), PNP_IO(0x34, 2),
    PNP_IO(0x38, 2), PNP_IO(0x3c, 2),
    PNP_IO(0xa0, 2), PNP_IO(0xa4, 2), PNP_IO(0xa8, 2),
    PNP_IO(0xac, 2), PNP_IO(0xb0, 2), PNP_IO(0xb4, 2),
    PNP_IO(0xb8, 2), PNP_IO(0xbc, 2), PNP_IO(0x4d0, 2),
    PNP_IRQ(2), PNP_END_BLOCKS,
};

static inline unsigned int
pnp_pic_alias_mask(unsigned int mask, unsigned long long reported)
{
    return mask | ((mask & (1U << 2)) && reported == 1
                   ? PNP_PIC_ALIAS_FLAG : 0);
}

// PNP0200: PC/AT DMA controllers and the seven page registers.
// DMA channel 4 is the cascade; peripheral channels are not reserved.
u8 PnpDmaNode[] PNP_NODE_STORAGE = {
    PNP_SYSTEM_NODE(69, 3, 0x02, 0x00, 0x01),
    PNP_IO(0x00, 16), PNP_IO(0x81, 3), PNP_IO(0x87, 1),
    PNP_IO(0x89, 3), PNP_IO(0x8f, 1), PNP_IO(0xc0, 32),
    0x2a, 0x10, 0x02, PNP_END_BLOCKS,
};

u8 PnpPitNode[] PNP_NODE_STORAGE = {
    PNP_SYSTEM_NODE(29, 4, 0x01, 0x00, 0x02),
    PNP_IO(0x40, 4), PNP_IRQ(0), PNP_END_BLOCKS,
};

u8 PnpRtcNode[] PNP_NODE_STORAGE = {
    PNP_SYSTEM_NODE(29, 5, 0x0b, 0x00, 0x03),
    PNP_IO(0x70, 2), PNP_IRQ(8), PNP_END_BLOCKS,
};

// Fixed NE2000-compatible Ethernet adapter, not an ISA PnP CSN.
u8 PnpNe2000Node[] PNP_NODE_STORAGE = {
    29, 0, PNP_NE2000_HANDLE, 0x41, 0xd0, 0x80, 0xd6,
    0x02, 0x00, 0x00, 0x03, 0,
    PNP_IO(0, 32), PNP_IRQ(0), PNP_END_BLOCKS,
};

// Wire record: little-endian I/O base, IRQ, reserved zero.
static inline int
pnp_ne2000_configure(unsigned long long record)
{
    unsigned int base = record & 0xffff;
    unsigned int irq = (record >> 16) & 0xff;
    const unsigned int valid_irqs = 0xde38;
    if (record >> 24 || base < 0x100 || base > 0xffe0
        || (base & 31) || irq >= 16 || !(valid_irqs & (1U << irq)))
        return 0;

    PnpNe2000Node[14] = PnpNe2000Node[16] = base & 0xff;
    PnpNe2000Node[15] = PnpNe2000Node[17] = base >> 8;
    PnpNe2000Node[21] = (1U << irq) & 0xff;
    PnpNe2000Node[22] = (1U << irq) >> 8;
    return 1;
}

// PNPB003: Sound Blaster 16 compatible DSP/mixer resource node.
// Describe only the implemented I/O ranges, not unimplemented options.
u8 PnpSb16Node[] PNP_NODE_STORAGE = {
    51, 0, PNP_SB16_HANDLE, 0x41, 0xd0, 0xb0, 0x03,
    0x04, 0x01, 0x00, 0x03, 0,
    PNP_IO(0, 3), PNP_IO(0, 1), PNP_IO(0, 4), PNP_IRQ(0),
    0x2a, 0, 0x00, // 8-bit DMA, compatibility mode
    0x2a, 0, 0x02, // 16-bit DMA, compatibility mode
    PNP_END_BLOCKS,
};

// Eight-byte record: LE base, IRQ, low DMA, high DMA, three zero bytes.
static inline int
pnp_sb16_configure(unsigned long long record)
{
    unsigned int base = record & 0xffff;
    unsigned int irq = (record >> 16) & 0xff;
    unsigned int low = (record >> 24) & 0xff;
    unsigned int high = (record >> 32) & 0xff;
    if (record >> 40 || (base != 0x220 && base != 0x240
        && base != 0x260 && base != 0x280)
        || (irq != 5 && irq != 7 && irq != 9 && irq != 10)
        || (low != 0 && low != 1 && low != 3)
        || high < 5 || high > 7)
        return 0;

    const unsigned int offsets[] = {4, 10, 12};
    for (unsigned int i = 0; i < 3; i++) {
        unsigned int port = base + offsets[i];
        unsigned int pos = 12 + i * 8;
        PnpSb16Node[pos + 2] = PnpSb16Node[pos + 4] = port & 0xff;
        PnpSb16Node[pos + 3] = PnpSb16Node[pos + 5] = port >> 8;
    }
    PnpSb16Node[37] = (1U << irq) & 0xff;
    PnpSb16Node[38] = (1U << irq) >> 8;
    PnpSb16Node[40] = 1U << low;
    PnpSb16Node[43] = 1U << high;
    return 1;
}

static inline unsigned int
pnp_core_node_mask(unsigned long long reported)
{
    return 3U | (reported <= PNP_CORE_BITS ? reported << 2 : 0);
}

static inline unsigned int
pnp_next_node(unsigned int mask, unsigned int handle)
{
    while (++handle < PNP_HANDLE_LIMIT)
        if (mask & (1U << handle))
            return handle;
    return 0xff;
}

static inline unsigned int
pnp_core_node_size(unsigned int handle, unsigned int mask)
{
    switch (handle) {
    case 0: return 26;
    case 1: return 18;
    case 2: return mask & PNP_PIC_ALIAS_FLAG ? sizeof(PnpPicAliasNode)
                                            : sizeof(PnpPicNode);
    case 3: return sizeof(PnpDmaNode);
    case 4: return sizeof(PnpPitNode);
    case 5: return sizeof(PnpRtcNode);
    case PNP_NE2000_HANDLE: return sizeof(PnpNe2000Node);
    case PNP_SB16_HANDLE: return sizeof(PnpSb16Node);
    default: return 0;
    }
}

#endif
