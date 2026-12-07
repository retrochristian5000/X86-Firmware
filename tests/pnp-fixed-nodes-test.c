// SPDX-License-Identifier: LGPL-3.0-or-later
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
#define PNP_NODE_STORAGE
#include "../src/pnp-fixed-nodes.h"

static void check_node(const u8 *node, unsigned int size, unsigned int handle)
{
    assert(node[0] == size && node[1] == 0 && node[2] == handle);
    assert(node[10] == 3 && node[11] == 0);
    unsigned int pos = 12;
    for (unsigned int block = 0; block < 3; block++) {
        for (;;) {
            assert(pos < size);
            unsigned int tag = node[pos++];
            unsigned int len = tag & 7;
            assert(!(tag & 0x80) && pos + len <= size);
            pos += len;
            if (tag == 0x79)
                break;
            assert(block == 0);
        }
    }
    assert(pos == size);
}

int main(void)
{
    check_node(PnpPicNode, sizeof(PnpPicNode), 2);
    check_node(PnpPicAliasNode, sizeof(PnpPicAliasNode), 2);
    assert(pnp_core_node_size(2, 4) == 45);
    assert(pnp_core_node_size(2, 4 | PNP_PIC_ALIAS_FLAG) == 157);
    for (unsigned int i = 0; i < 17; i++) {
        unsigned int pos = 12 + 8 * i;
        unsigned int base = i < 8 ? 0x20 + 4 * i :
            i < 16 ? 0xa0 + 4 * (i - 8) : 0x4d0;
        assert(PnpPicAliasNode[pos] == 0x47);
        assert(PnpPicAliasNode[pos + 1] == 1);
        assert((unsigned int)(PnpPicAliasNode[pos + 2] |
                (PnpPicAliasNode[pos + 3] << 8)) == base);
        assert(PnpPicAliasNode[pos + 2] == PnpPicAliasNode[pos + 4]);
        assert(PnpPicAliasNode[pos + 3] == PnpPicAliasNode[pos + 5]);
        assert(PnpPicAliasNode[pos + 7] == 2);
    }
    for (unsigned int mask = 0; mask < 64; mask++) {
        for (unsigned int report = 0; report < 256; report++) {
            assert(pnp_pic_alias_mask(mask, report) ==
                   (mask | ((mask & 4) && report == 1 ? PNP_PIC_ALIAS_FLAG : 0)));
        }
    }
    check_node(PnpDmaNode, sizeof(PnpDmaNode), 3);
    check_node(PnpPitNode, sizeof(PnpPitNode), 4);
    check_node(PnpRtcNode, sizeof(PnpRtcNode), 5);
    assert(PnpDmaNode[60] == 0x2a && PnpDmaNode[61] == 0x10);
    for (unsigned int bits = 0; bits < 256; bits++) {
        unsigned int mask = pnp_core_node_mask(bits);
        assert(mask == (3U | (bits <= 15 ? bits << 2 : 0)));
        unsigned int seen = 1;
        for (unsigned int handle = pnp_next_node(mask, 0); handle != 0xff;
             handle = pnp_next_node(mask, handle)) {
            assert(handle < PNP_HANDLE_LIMIT);
            seen |= 1U << handle;
        }
        assert(seen == mask);
    }
    check_node(PnpNe2000Node, sizeof(PnpNe2000Node), PNP_NE2000_HANDLE);
    const unsigned int irqs[] = {3, 4, 5, 9, 10, 11, 12, 14, 15};
    for (unsigned int i = 0; i < sizeof(irqs) / sizeof(irqs[0]); i++) {
        unsigned int irq = irqs[i];
        assert(pnp_ne2000_configure(0x300 | (irq << 16)));
        assert(PnpNe2000Node[14] == 0 && PnpNe2000Node[15] == 3);
        assert(PnpNe2000Node[16] == 0 && PnpNe2000Node[17] == 3);
        assert(PnpNe2000Node[19] == 32);
        assert((unsigned int)(PnpNe2000Node[21] | (PnpNe2000Node[22] << 8)) ==
               (1U << irq));
    }
    assert(pnp_ne2000_configure(0x320 | (3U << 16)));
    assert(PnpNe2000Node[14] == 0x20 && PnpNe2000Node[15] == 3);
    assert(!pnp_ne2000_configure(0x301 | (3U << 16)));
    assert(!pnp_ne2000_configure(0x300 | (2U << 16)));
    assert(!pnp_ne2000_configure(0x300 | (16U << 16)));
    assert(!pnp_ne2000_configure(0x1000000 | 0x30300));
    assert(!pnp_ne2000_configure(0));
    assert(pnp_next_node(3 | (1U << PNP_NE2000_HANDLE) |
                         PNP_PIC_ALIAS_FLAG, 1) == PNP_NE2000_HANDLE);
    assert(pnp_next_node(0x7f, PNP_NE2000_HANDLE) == 0xff);
    assert(pnp_core_node_size(PNP_NE2000_HANDLE, 0) == 29);
    check_node(PnpSb16Node, sizeof(PnpSb16Node), PNP_SB16_HANDLE);
    const unsigned int sb_irqs[] = {5, 7, 9, 10};
    const unsigned int sb_low[] = {0, 1, 3};
    for (unsigned int base = 0x220; base <= 0x280; base += 0x20)
        for (unsigned int i = 0; i < 4; i++)
            for (unsigned int j = 0; j < 3; j++)
                for (unsigned int high = 5; high <= 7; high++) {
                    unsigned int irq = sb_irqs[i], low = sb_low[j];
                    uint64_t record = base | (irq << 16) |
                        ((uint64_t)low << 24) | ((uint64_t)high << 32);
                    assert(pnp_sb16_configure(record));
                    assert((unsigned)(PnpSb16Node[14] |
                        (PnpSb16Node[15] << 8)) == base + 4);
                    assert((unsigned)(PnpSb16Node[22] |
                        (PnpSb16Node[23] << 8)) == base + 10);
                    assert((unsigned)(PnpSb16Node[30] |
                        (PnpSb16Node[31] << 8)) == base + 12);
                    assert((unsigned)(PnpSb16Node[37] |
                        (PnpSb16Node[38] << 8)) == (1U << irq));
                    assert(PnpSb16Node[40] == (1U << low));
                    assert(PnpSb16Node[43] == (1U << high));
                }
    assert(!pnp_sb16_configure(0));
    assert(!pnp_sb16_configure(0x0501020220ULL)); // IRQ2
    assert(!pnp_sb16_configure(0x0401050220ULL)); // DMA cascade
    assert(!pnp_sb16_configure(0x0504050220ULL)); // invalid low DMA
    assert(!pnp_sb16_configure(0x010501050220ULL)); // reserved
    assert(pnp_next_node(0x180, 6) == PNP_SB16_HANDLE);
    assert(pnp_next_node(0x180, 7) == 0xff);
    assert(pnp_core_node_size(PNP_SB16_HANDLE, 0) == sizeof(PnpSb16Node));
    return 0;
}
