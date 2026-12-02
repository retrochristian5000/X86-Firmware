// SPDX-License-Identifier: LGPL-3.0-or-later
#include "../src/fw/i440fx-dram.h"

#define CHECK(x) do { if (!(x)) __builtin_trap(); } while (0)
#define M (1U << 20)

int main(void)
{
    struct i440fx_dram_geometry g;
    for (unsigned int value = 0; value < 256; value++) {
        unsigned int post = i440fx_dramc_post_value(value);
        CHECK(post == ((value & 0x10) | 0x41));
        CHECK(i440fx_dramc_post_value(post) == post);
    }
    const unsigned char one[] = {4,4,4,4,4,4,4,4};
    CHECK(!i440fx_decode_dram(one, 0xfffc, &g));
    CHECK(g.top == 32*M && g.populated == 1);
    const unsigned char mixed[] = {16,16,20,21,21,21,21,21};
    CHECK(!i440fx_decode_dram(mixed, 0xff9c, &g));
    CHECK(g.top == 168*M && g.populated == 3);
    const unsigned char max[] = {16,32,48,64,80,96,112,128};
    CHECK(!i440fx_decode_dram(max, 0, &g));
    CHECK(g.top == 1024*M && g.populated == 8);
    CHECK(i440fx_dram_pins_valid(one, 0));
    CHECK(i440fx_dram_pins_valid(mixed, 0));
    CHECK(!i440fx_dram_pins_valid(max, 0));
    CHECK(i440fx_dram_pins_valid(max, I440FX_PMCCFG_ELME));
    const unsigned char upper_only[] = {0,0,0,0,0,0,0,1};
    CHECK(!i440fx_dram_pins_valid(upper_only, 0));
    CHECK(i440fx_dram_pins_valid(upper_only, I440FX_PMCCFG_ELME));
    const unsigned char empty[] = {0,0,0,0,0,0,0,0};
    const unsigned char reset[] = {1,1,1,1,1,1,1,1};
    const unsigned char decreasing[] = {4,3,3,3,3,3,3,3};
    const unsigned char bad_size[] = {3,3,3,3,3,3,3,3};
    const unsigned char too_big[] = {16,32,48,64,80,96,112,129};
    CHECK(i440fx_decode_dram(empty, 0xffff, &g));
    CHECK(i440fx_decode_dram(empty, 0, &g));
    CHECK(i440fx_decode_dram(reset, 0, &g));
    CHECK(i440fx_decode_dram(decreasing, 0xfff0, &g));
    CHECK(i440fx_decode_dram(bad_size, 0xfffc, &g));
    CHECK(i440fx_decode_dram(too_big, 0, &g));
    CHECK(i440fx_decode_dram(one, 0xffff, &g));
    CHECK(i440fx_decode_dram(one, 0, &g));
    return 0;
}
