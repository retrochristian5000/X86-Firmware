// SPDX-License-Identifier: LGPL-3.0-or-later
#ifndef __I440FX_DRAM_H
#define __I440FX_DRAM_H

#define I440FX_DRAM_ROWS 8
#define I440FX_PMCCFG_ELME 0x40 // Bit 14 in the high configuration byte
#define I440FX_DRB_UNIT (8U << 20)
#define I440FX_DRAM_MAX (1U << 30)
#define I440FX_DRAMC_DRQE 0x40
#define I440FX_DRAMC_DEDM 0x20
#define I440FX_DRAMC_DRFT 0x10
#define I440FX_DRAMC_DRR  0x07
#define I440FX_DRAMC_NORMAL 0x01

// Finish POST with normal refresh and no EDO detection. Keep the board's
// existing refresh type rather than guessing its installed DRAM technology.
static inline unsigned char
i440fx_dramc_post_value(unsigned char old)
{
    return (old & I440FX_DRAMC_DRFT) | I440FX_DRAMC_DRQE
        | I440FX_DRAMC_NORMAL;
}

// After validating monotonic DRBs, check the PC8 multiplexed-pin strap.
// Without RAS6#/RAS7#, neither upper row may contribute capacity.
static inline int
i440fx_dram_pins_valid(const unsigned char drb[I440FX_DRAM_ROWS],
                      unsigned char pmccfg_hi)
{
    return (pmccfg_hi & I440FX_PMCCFG_ELME)
        || drb[5] == drb[7];
}

struct i440fx_dram_geometry {
    unsigned int top;
    unsigned int populated;
};

// Intel 290549-001 sections 3.2.15 and 3.2.19.
// Each DRB is an exclusive cumulative boundary in 8 MiB units.
// Empty rows repeat the preceding boundary and have DRT type 3.
static inline int
i440fx_decode_dram(const unsigned char drb[I440FX_DRAM_ROWS],
                   unsigned int drt, struct i440fx_dram_geometry *out)
{
    unsigned int prev = 0, populated = 0;
    for (unsigned int i = 0; i < I440FX_DRAM_ROWS; i++) {
        unsigned int end = drb[i];
        unsigned int type = (drt >> (2 * i)) & 3;
        if (end < prev || end > I440FX_DRAM_MAX / I440FX_DRB_UNIT)
            return -1;
        unsigned int units = end - prev;
        if (type == 3) {
            if (units)
                return -1;
        } else {
            // 8, 16, 32, 64 or 128 MiB per 64-bit row.
            if (!units || units > 16 || (units & (units - 1)))
                return -1;
            populated++;
        }
        prev = end;
    }
    if (!populated)
        return -1;
    out->top = prev * I440FX_DRB_UNIT;
    out->populated = populated;
    return 0;
}

#endif
