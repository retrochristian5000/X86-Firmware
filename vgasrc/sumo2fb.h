// SPDX-License-Identifier: LGPL-3.0-only
#ifndef __SUMO2FB_H
#define __SUMO2FB_H

/* First SeaVGABIOS handoff fragment for AMD Llano SUMO2 (HD 6410D).
 * Register definitions and pixel/viewport units follow AMD's MIT-licensed
 * Radeon Linux driver, evergreen_reg.h and atombios_crtc.c (v6.12).
 * Caller supplies a stable snapshot from DCE pipe 0 or 1 (offset +0xc00).
 * No register access or device initialization takes place in this code.
 */
#define SUMO2_VENDOR_AMD 0x1002
#define SUMO2_DESKTOP_ID 0x9644
#define SUMO2_MOBILE_ID  0x9645

struct sumo2_scanout {
    u32 grph_enable;       // 0x6800
    u32 grph_control;      // 0x6804
    u32 grph_swap;         // 0x680c
    u32 primary_low;       // 0x6810
    u32 pitch_pixels;      // 0x6818
    u32 primary_high;      // 0x681c
    u32 surface_offset_x;  // 0x6824
    u32 surface_offset_y;  // 0x6828
    u32 x_start;          // 0x682c
    u32 y_start;          // 0x6830
    u32 x_end;            // 0x6834
    u32 y_end;            // 0x6838
    u32 grph_update;       // 0x6844
    u32 viewport_start;    // 0x6d70
    u32 viewport_size;     // 0x6d74
    u32 crtc_control;      // 0x6e70
    u32 crtc_blank;        // 0x6e74
};

/* Platform-confirmed mapping of the UMA VRAM window. A GPU address is
 * not a CPU address, nor is PCI aperture size installed memory. Do not
 * construct this mapping from an unvalidated BAR or assume an identity
 * mapping. */
struct sumo2_mapping {
    u16 vendor, device;
    u8 pipe;
    u64 gpu_vram_base;
    u64 cpu_aperture_base;
    u64 aperture_bytes;
    u64 vram_bytes;
};

struct sumo2_framebuffer {
    u32 address, stride, bytes;
    u16 width, height;
    u8 bpp;
};

/* Accept only an already initialized, unpanned, full-surface, linear
 * RGB565 or XRGB8888 scanout. The generic VBE backend cannot handle
 * tiling, rotation/cropping, byte swaps, or 10-bit / indexed formats.
 * Preserve the output on refusal. A full pitch*height allocation must
 * be accessible below 4 GiB, including padding after the final row.
 */
static inline int
sumo2fb_decode(const struct sumo2_mapping *map,
               const struct sumo2_scanout *r,
               struct sumo2_framebuffer *out)
{
    if (!map || !r || !out || map->vendor != SUMO2_VENDOR_AMD
        || (map->device != SUMO2_DESKTOP_ID && map->device != SUMO2_MOBILE_ID)
        || map->pipe > 1 || !(r->grph_enable & 1)
        || !(r->crtc_control & 1) || (r->crtc_blank & (1u << 8))
        || (r->grph_update & ((1u << 2) | (1u << 16))))
        return -1;

    u32 depth = r->grph_control & 3;
    u32 format = (r->grph_control >> 8) & 7;
    u32 array = (r->grph_control >> 20) & 7;
    u32 bytes_per_pixel;

    if (array > 1 || r->grph_swap)
        return -1;
    if (depth == 1 && format == 1)
        bytes_per_pixel = 2;
    else if (depth == 2 && format == 0)
        bytes_per_pixel = 4;
    else
        return -1;

    if (r->surface_offset_x || r->surface_offset_y || r->x_start
        || r->y_start || r->viewport_start || !r->x_end || !r->y_end
        || r->x_end > 0xffff || r->y_end > 0xffff
        || r->viewport_size != ((r->x_end << 16) | r->y_end)
        || r->pitch_pixels < r->x_end
        || r->pitch_pixels > 0xffff / bytes_per_pixel
        || (r->primary_low & 0xff))
        return -1;

    u32 stride = r->pitch_pixels * bytes_per_pixel;
    u32 bytes = stride * r->y_end;
    u64 surface = ((u64)r->primary_high << 32) | r->primary_low;
    if (surface < map->gpu_vram_base)
        return -1;

    u64 offset = surface - map->gpu_vram_base;
    u64 limit = map->aperture_bytes < map->vram_bytes
        ? map->aperture_bytes : map->vram_bytes;
    if (offset >= limit || bytes > limit - offset
        || !map->cpu_aperture_base || map->cpu_aperture_base > 0xffffffffu
        || offset > 0xffffffffu - map->cpu_aperture_base)
        return -1;

    u64 address = map->cpu_aperture_base + offset;
    if ((u64)bytes > 0x100000000ULL - address)
        return -1;

    out->address = address;
    out->stride = stride;
    out->bytes = bytes;
    out->width = r->x_end;
    out->height = r->y_end;
    out->bpp = bytes_per_pixel * 8;
    return 0;
}

/* Only a verified platform handoff may call this. No default selection
 * or live MMIO access until real HP or a dedicated QEMU model is checked. */
int sumo2fb_install(const struct sumo2_mapping *map,
                    const struct sumo2_scanout *regs);

#endif
