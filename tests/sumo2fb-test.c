// SPDX-License-Identifier: GPL-2.0-or-later
#include <stdint.h>
#include <assert.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#include "../vgasrc/sumo2fb.h"

#define MiB (1024u * 1024u)
static const struct sumo2_mapping mapping = {
    .vendor=0x1002, .device=0x9644, .pipe=0,
    .gpu_vram_base=0x120000000ULL, .cpu_aperture_base=0xc0000000ULL,
    .aperture_bytes=256*MiB, .vram_bytes=64*MiB,
};
static const struct sumo2_scanout scanout = {
    .grph_enable=1, .grph_control=2, .primary_low=0x20400000,
    .primary_high=1, .pitch_pixels=1024, .x_end=800, .y_end=600,
    .viewport_size=(800u<<16)|600, .crtc_control=1,
};
static struct sumo2_framebuffer fb;
static unsigned checks;
static void refuse(struct sumo2_mapping map, struct sumo2_scanout reg)
{
    struct sumo2_framebuffer prev;
    memset(&fb, 0xa5, sizeof(fb));
    memcpy(&prev, &fb, sizeof(prev));
    assert(sumo2fb_decode(&map, &reg, &fb)==-1);
    assert(!memcmp(&prev,&fb,sizeof(fb)));
    checks++;
}
#define REG_REFUSE(field,value) do { struct sumo2_scanout r=scanout; \
    r.field=(value); refuse(mapping,r); } while (0)
#define MAP_REFUSE(field,value) do { struct sumo2_mapping m=mapping; \
    m.field=(value); refuse(m,scanout); } while (0)
int main(void)
{
    assert(!sumo2fb_decode(&mapping,&scanout,&fb));
    assert(fb.address==0xc0400000&&fb.stride==4096&&fb.bytes==2457600
           &&fb.width==800&&fb.height==600&&fb.bpp==32);
    checks++;
    struct sumo2_scanout r=scanout;
    struct sumo2_mapping m=mapping;
    r.grph_control=1u|(1u<<8)|(1u<<20);
    m.device=0x9645; m.pipe=1;
    assert(!sumo2fb_decode(&m,&r,&fb)&&fb.stride==2048&&fb.bpp==16);
    checks++;
    REG_REFUSE(grph_enable,0); REG_REFUSE(crtc_control,0);
    REG_REFUSE(crtc_blank,1u<<8);
    REG_REFUSE(grph_update,1u<<2); REG_REFUSE(grph_update,1u<<16);
    REG_REFUSE(grph_control,2u|(2u<<20));
    REG_REFUSE(grph_control,2u|(4u<<20));
    REG_REFUSE(grph_control,2u|(1u<<8));
    REG_REFUSE(grph_control,0); REG_REFUSE(grph_control,1);
    REG_REFUSE(grph_swap,1); REG_REFUSE(grph_swap,1u<<4);
    REG_REFUSE(primary_low,0x20400001);
    REG_REFUSE(primary_high,0);
    REG_REFUSE(surface_offset_x,1); REG_REFUSE(surface_offset_y,1);
    REG_REFUSE(x_start,1); REG_REFUSE(y_start,1);
    REG_REFUSE(x_end,0); REG_REFUSE(y_end,0);
    REG_REFUSE(x_end,65536); REG_REFUSE(y_end,65536);
    REG_REFUSE(viewport_start,1); REG_REFUSE(viewport_size,0);
    REG_REFUSE(pitch_pixels,799); REG_REFUSE(pitch_pixels,16384);
    MAP_REFUSE(vendor,0x1234); MAP_REFUSE(device,0x5159);
    MAP_REFUSE(pipe,2); MAP_REFUSE(vram_bytes,4*MiB);
    MAP_REFUSE(aperture_bytes,4*MiB); MAP_REFUSE(cpu_aperture_base,0);
    MAP_REFUSE(cpu_aperture_base,0x100000000ULL);
    MAP_REFUSE(cpu_aperture_base,0xfff00000ULL);
    MAP_REFUSE(cpu_aperture_base,0xffa00000ULL);
    MAP_REFUSE(gpu_vram_base,0x120400001ULL);
    m=mapping; m.vram_bytes=4*MiB+2457600;
    assert(!sumo2fb_decode(&m,&scanout,&fb)); checks++;
    m.vram_bytes--; refuse(m,scanout);
    assert(checks==40);
    return 0;
}
