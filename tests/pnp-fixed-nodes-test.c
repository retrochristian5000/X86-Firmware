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
        assert((PnpPicAliasNode[pos + 2] |
                (PnpPicAliasNode[pos + 3] << 8)) == base);
        assert(PnpPicAliasNode[pos + 2] == PnpPicAliasNode[pos + 4]);
        assert(PnpPicAliasNode[pos + 3] == PnpPicAliasNode[pos + 5]);
        assert(PnpPicAliasNode[pos + 7] == 2);
    }
    for (unsigned int mask = 0; mask < 64; mask++) {
        for (unsigned int report = 0; report < 256; report++) {
            assert(pnp_pic_alias_mask(mask, report) ==
                   (mask | ((mask & 4) && report == 1 ? 64 : 0)));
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
    return 0;
}
