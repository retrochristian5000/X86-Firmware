//  QEMU Cirrus CLGD 54xx VGABIOS Extension.
//
// Copyright (C) 2009  Kevin O'Connor <kevin@koconnor.net>
//  Copyright (c) 2004 Makoto Suzuki (suzu)
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "biosvar.h" // GET_GLOBAL
#include "clext-address.h" // cirrus_start_decode
#include "clext-hdr.h" // cirrus_mode_hdr
#include "clext-pci.h" // cirrus_pci_framebuffer
#include "bregs.h" // struct bregs
#include "hw/pci.h" // pci_config_readl
#include "hw/pci_regs.h" // PCI_BASE_ADDRESS_0
#include "output.h" // dprintf
#include "std/vbe.h" // VBE_RETURN_STATUS_FAILED
#include "stdvga.h" // VGAREG_SEQU_ADDRESS
#include "clext-ddc.h" // clext_ddc_read
#include "string.h" // memset16_far
#include "vgabios.h" // SET_VGA
#include "vgautil.h" // VBE_total_memory


/****************************************************************
 * Cirrus mode tables
 ****************************************************************/

/* VGA */
static u16 cseq_vga[] VAR16 = {0x0007,0xffff};
static u16 cgraph_vga[] VAR16 = {0x0009,0x000a,0x000b,0xffff};
static u16 ccrtc_vga[] VAR16 = {0x001a,0x001b,0x001d,0xffff};

/* extensions */
static u16 cgraph_svgacolor[] VAR16 = {
    0x0000,0x0001,0x0002,0x0003,0x0004,0x4005,0x0506,0x0f07,0xff08,
    0x0009,0x000a,0x000b,
    0xffff
};
/* 640x480x8 */
static u16 cseq_640x480x8[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1107,
    0x580b,0x580c,0x580d,0x580e,
    0x0412,0x0013,0x2017,
    0x331b,0x331c,0x331d,0x331e,
    0xffff
};
static u16 ccrtc_640x480x8[] VAR16 = {
    0x2c11,
    0x5f00,0x4f01,0x4f02,0x8003,0x5204,0x1e05,0x0b06,0x3e07,
    0x4009,0x000c,0x000d,
    0xea10,0xdf12,0x5013,0x4014,0xdf15,0x0b16,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};
/* 640x480x16 */
static u16 cseq_640x480x16[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1707,
    0x580b,0x580c,0x580d,0x580e,
    0x0412,0x0013,0x2017,
    0x331b,0x331c,0x331d,0x331e,
    0xffff
};
static u16 ccrtc_640x480x16[] VAR16 = {
    0x2c11,
    0x5f00,0x4f01,0x4f02,0x8003,0x5204,0x1e05,0x0b06,0x3e07,
    0x4009,0x000c,0x000d,
    0xea10,0xdf12,0xa013,0x4014,0xdf15,0x0b16,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};
/* 640x480x24 */
static u16 cseq_640x480x24[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1507,
    0x580b,0x580c,0x580d,0x580e,
    0x0412,0x0013,0x2017,
    0x331b,0x331c,0x331d,0x331e,
    0xffff
};
static u16 ccrtc_640x480x24[] VAR16 = {
    0x2c11,
    0x5f00,0x4f01,0x4f02,0x8003,0x5204,0x1e05,0x0b06,0x3e07,
    0x4009,0x000c,0x000d,
    0xea10,0xdf12,0xf013,0x4014,0xdf15,0x0b16,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};
/* 800x600x8 */
static u16 cseq_800x600x8[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1107,
    0x230b,0x230c,0x230d,0x230e,
    0x0412,0x0013,0x2017,
    0x141b,0x141c,0x141d,0x141e,
    0xffff
};
static u16 ccrtc_800x600x8[] VAR16 = {
    0x2311,0x7d00,0x6301,0x6302,0x8003,0x6b04,0x1a05,0x9806,0xf007,
    0x6009,0x000c,0x000d,
    0x7d10,0x5712,0x6413,0x4014,0x5715,0x9816,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};
/* 800x600x16 */
static u16 cseq_800x600x16[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1707,
    0x230b,0x230c,0x230d,0x230e,
    0x0412,0x0013,0x2017,
    0x141b,0x141c,0x141d,0x141e,
    0xffff
};
static u16 ccrtc_800x600x16[] VAR16 = {
    0x2311,0x7d00,0x6301,0x6302,0x8003,0x6b04,0x1a05,0x9806,0xf007,
    0x6009,0x000c,0x000d,
    0x7d10,0x5712,0xc813,0x4014,0x5715,0x9816,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};
/* 800x600x24 */
static u16 cseq_800x600x24[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1507,
    0x230b,0x230c,0x230d,0x230e,
    0x0412,0x0013,0x2017,
    0x141b,0x141c,0x141d,0x141e,
    0xffff
};
static u16 ccrtc_800x600x24[] VAR16 = {
    0x2311,0x7d00,0x6301,0x6302,0x8003,0x6b04,0x1a05,0x9806,0xf007,
    0x6009,0x000c,0x000d,
    0x7d10,0x5712,0x2c13,0x4014,0x5715,0x9816,0xc317,0xff18,
    0x001a,0x321b,0x001d,
    0xffff
};
/* 1024x768x8 */
static u16 cseq_1024x768x8[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1107,
    0x760b,0x760c,0x760d,0x760e,
    0x0412,0x0013,0x2017,
    0x341b,0x341c,0x341d,0x341e,
    0xffff
};
static u16 ccrtc_1024x768x8[] VAR16 = {
    0x2911,0xa300,0x7f01,0x7f02,0x8603,0x8304,0x9405,0x2406,0xf507,
    0x6009,0x000c,0x000d,
    0x0310,0xff12,0x8013,0x4014,0xff15,0x2416,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};
/* 1024x768x16 */
static u16 cseq_1024x768x16[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1707,
    0x760b,0x760c,0x760d,0x760e,
    0x0412,0x0013,0x2017,
    0x341b,0x341c,0x341d,0x341e,
    0xffff
};
static u16 ccrtc_1024x768x16[] VAR16 = {
    0x2911,0xa300,0x7f01,0x7f02,0x8603,0x8304,0x9405,0x2406,0xf507,
    0x6009,0x000c,0x000d,
    0x0310,0xff12,0x0013,0x4014,0xff15,0x2416,0xc317,0xff18,
    0x001a,0x321b,0x001d,
    0xffff
};
/* 1024x768x24 */
static u16 cseq_1024x768x24[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1507,
    0x760b,0x760c,0x760d,0x760e,
    0x0412,0x0013,0x2017,
    0x341b,0x341c,0x341d,0x341e,
    0xffff
};
static u16 ccrtc_1024x768x24[] VAR16 = {
    0x2911,0xa300,0x7f01,0x7f02,0x8603,0x8304,0x9405,0x2406,0xf507,
    0x6009,0x000c,0x000d,
    0x0310,0xff12,0x8013,0x4014,0xff15,0x2416,0xc317,0xff18,
    0x001a,0x321b,0x001d,
    0xffff
};
/* 1280x1024x8 */
static u16 cseq_1280x1024x8[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1107,
    0x760b,0x760c,0x760d,0x760e,
    0x0412,0x0013,0x2017,
    0x341b,0x341c,0x341d,0x341e,
    0xffff
};
static u16 ccrtc_1280x1024x8[] VAR16 = {
    0x2911,0xc300,0x9f01,0x9f02,0x8603,0x8304,0x9405,0x2406,0xf707,
    0x6009,0x000c,0x000d,
    0x0310,0xff12,0xa013,0x4014,0xff15,0x2416,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};
/* 1280x1024x16 */
static u16 cseq_1280x1024x16[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1707,
    0x760b,0x760c,0x760d,0x760e,
    0x0412,0x0013,0x2017,
    0x341b,0x341c,0x341d,0x341e,
    0xffff
};
static u16 ccrtc_1280x1024x16[] VAR16 = {
    0x2911,0xc300,0x9f01,0x9f02,0x8603,0x8304,0x9405,0x2406,0xf707,
    0x6009,0x000c,0x000d,
    0x0310,0xff12,0x4013,0x4014,0xff15,0x2416,0xc317,0xff18,
    0x001a,0x321b,0x001d,
    0xffff
};

/* 1600x1200x8 */
static u16 cseq_1600x1200x8[] VAR16 = {
    0x0300,0x2101,0x0f02,0x0003,0x0e04,0x1107,
    0x760b,0x760c,0x760d,0x760e,
    0x0412,0x0013,0x2017,
    0x341b,0x341c,0x341d,0x341e,
    0xffff
};
static u16 ccrtc_1600x1200x8[] VAR16 = {
    0x2911,0xc300,0x9f01,0x9f02,0x8603,0x8304,0x9405,0x2406,0xf707,
    0x6009,0x000c,0x000d,
    0x0310,0xff12,0xc813,0x4014,0xff15,0x2416,0xc317,0xff18,
    0x001a,0x221b,0x001d,
    0xffff
};

struct cirrus_mode_s {
    u16 mode, vesamode;
    struct vgamode_s info;

    u16 hidden_dac; /* 0x3c6 */
    u16 *seq; /* 0x3c4 */
    u16 *graph; /* 0x3ce */
    u16 *crtc; /* 0x3d4 */
};

static struct cirrus_mode_s cirrus_modes[] VAR16 = {
    {0x5f,0x101,{MM_PACKED,640,480,8,8,16,SEG_GRAPH},0x00,
     cseq_640x480x8,cgraph_svgacolor,ccrtc_640x480x8},
    {0x64,0x111,{MM_DIRECT,640,480,16,8,16,SEG_GRAPH},0xe1,
     cseq_640x480x16,cgraph_svgacolor,ccrtc_640x480x16},
    {0x66,0x110,{MM_DIRECT,640,480,15,8,16,SEG_GRAPH},0xf0,
     cseq_640x480x16,cgraph_svgacolor,ccrtc_640x480x16},
    {0x71,0x112,{MM_DIRECT,640,480,24,8,16,SEG_GRAPH},0xe5,
     cseq_640x480x24,cgraph_svgacolor,ccrtc_640x480x24},

    {0x5c,0x103,{MM_PACKED,800,600,8,8,16,SEG_GRAPH},0x00,
     cseq_800x600x8,cgraph_svgacolor,ccrtc_800x600x8},
    {0x65,0x114,{MM_DIRECT,800,600,16,8,16,SEG_GRAPH},0xe1,
     cseq_800x600x16,cgraph_svgacolor,ccrtc_800x600x16},
    {0x67,0x113,{MM_DIRECT,800,600,15,8,16,SEG_GRAPH},0xf0,
     cseq_800x600x16,cgraph_svgacolor,ccrtc_800x600x16},

    {0x60,0x105,{MM_PACKED,1024,768,8,8,16,SEG_GRAPH},0x00,
     cseq_1024x768x8,cgraph_svgacolor,ccrtc_1024x768x8},
    {0x74,0x117,{MM_DIRECT,1024,768,16,8,16,SEG_GRAPH},0xe1,
     cseq_1024x768x16,cgraph_svgacolor,ccrtc_1024x768x16},
    {0x68,0x116,{MM_DIRECT,1024,768,15,8,16,SEG_GRAPH},0xf0,
     cseq_1024x768x16,cgraph_svgacolor,ccrtc_1024x768x16},

    {0x78,0x115,{MM_DIRECT,800,600,24,8,16,SEG_GRAPH},0xe5,
     cseq_800x600x24,cgraph_svgacolor,ccrtc_800x600x24},
    {0x79,0x118,{MM_DIRECT,1024,768,24,8,16,SEG_GRAPH},0xe5,
     cseq_1024x768x24,cgraph_svgacolor,ccrtc_1024x768x24},

    {0x6d,0x107,{MM_PACKED,1280,1024,8,8,16,SEG_GRAPH},0x00,
     cseq_1280x1024x8,cgraph_svgacolor,ccrtc_1280x1024x8},
    {0x69,0x119,{MM_DIRECT,1280,1024,15,8,16,SEG_GRAPH},0xf0,
     cseq_1280x1024x16,cgraph_svgacolor,ccrtc_1280x1024x16},
    {0x75,0x11a,{MM_DIRECT,1280,1024,16,8,16,SEG_GRAPH},0xe1,
     cseq_1280x1024x16,cgraph_svgacolor,ccrtc_1280x1024x16},

    {0x7b,0xffff,{MM_PACKED,1600,1200,8,8,16,SEG_GRAPH},0x00,
     cseq_1600x1200x8,cgraph_svgacolor,ccrtc_1600x1200x8},
};

static struct cirrus_mode_s mode_switchback VAR16 =
    {0xfe,0xffff,{0xff},0,cseq_vga,cgraph_vga,ccrtc_vga};

int
is_cirrus_mode(struct vgamode_s *vmode_g)
{
    return (vmode_g >= &cirrus_modes[0].info
            && vmode_g <= &cirrus_modes[ARRAY_SIZE(cirrus_modes)-1].info);
}

// Extended modes must fit the detected VRAM. The 16-bit BIOS still
// uses 32-bit arithmetic for framebuffer sizes.
static int
cirrus_mode_fits(struct vgamode_s *mode)
{
    u32 pitch = stdvga_minimum_linelength(mode);
    u32 height = GET_GLOBAL(mode->height);
    return pitch && height && pitch * height <= GET_GLOBAL(VBE_total_memory);
}

struct vgamode_s *
clext_find_mode(int mode)
{
    struct cirrus_mode_s *table_g = cirrus_modes;
    while (table_g < &cirrus_modes[ARRAY_SIZE(cirrus_modes)]) {
        if (GET_GLOBAL(table_g->mode) == mode
            || (GET_GLOBAL(table_g->vesamode) != 0xffff
                && GET_GLOBAL(table_g->vesamode) == mode))
            return cirrus_mode_fits(&table_g->info) ? &table_g->info : NULL;
        table_g++;
    }
    return stdvga_find_mode(mode);
}

void
clext_list_modes(u16 seg, u16 *dest, u16 *last)
{
    int i;
    for (i=0; i<ARRAY_SIZE(cirrus_modes) && dest<last; i++) {
        u16 mode = GET_GLOBAL(cirrus_modes[i].vesamode);
        if (mode == 0xffff || !cirrus_mode_fits(&cirrus_modes[i].info))
            continue;
        SET_FARVAR(seg, *dest, mode);
        dest++;
    }
    stdvga_list_modes(seg, dest, last);
}


/****************************************************************
 * helper functions
 ****************************************************************/

int
clext_get_window(struct vgamode_s *curmode_g, int window)
{
    return stdvga_grdc_read(window + 9);
}

int
clext_set_window(struct vgamode_s *curmode_g, int window, int val)
{
    if (window < 0 || window > 1 || val < 0 || val >= 0x100)
        return -1;
    if (is_cirrus_mode(curmode_g) &&
        (u32)val * GET_GLOBAL(VBE_win_granularity) * 1024
        >= GET_GLOBAL(VBE_total_memory))
        return -1;
    stdvga_grdc_write(window + 9, val);
    return 0;
}

int
clext_get_linelength(struct vgamode_s *curmode_g)
{
    u16 crtc_addr = stdvga_get_crtc();
    u8 reg13 = stdvga_crtc_read(crtc_addr, 0x13);
    u8 reg1b = stdvga_crtc_read(crtc_addr, 0x1b);
    return (((reg1b & 0x10) << 4) + reg13) * 8 / stdvga_vram_ratio(curmode_g);
}

int
clext_set_linelength(struct vgamode_s *curmode_g, int val)
{
    val = cirrus_pitch_encode(val, stdvga_vram_ratio(curmode_g));
    if (val < 0)
        return -1;
    u16 crtc_addr = stdvga_get_crtc();
    stdvga_crtc_write(crtc_addr, 0x13, val);
    stdvga_crtc_mask(crtc_addr, 0x1b, 0x10, (val & 0x100) >> 4);
    return 0;
}

int
clext_get_displaystart(struct vgamode_s *curmode_g)
{
    u16 crtc_addr = stdvga_get_crtc();
    u8 b2 = stdvga_crtc_read(crtc_addr, 0x0c);
    u8 b1 = stdvga_crtc_read(crtc_addr, 0x0d);
    u8 b3 = stdvga_crtc_read(crtc_addr, 0x1b);
    u8 b4 = stdvga_crtc_read(crtc_addr, 0x1d);
    int val = cirrus_start_decode(b1, b2, b3, b4);
    return val * 4 / stdvga_vram_ratio(curmode_g);
}

int
clext_set_displaystart(struct vgamode_s *curmode_g, int val)
{
    val = cirrus_start_encode(val, stdvga_vram_ratio(curmode_g));
    if (val < 0)
        return -1;
    u16 crtc_addr = stdvga_get_crtc();
    stdvga_crtc_write(crtc_addr, 0x0d, val);
    stdvga_crtc_write(crtc_addr, 0x0c, val >> 8);
    // Screen Start A[19:16] lives in CR1D[7] and CR1B[3:2,0].
    stdvga_crtc_mask(crtc_addr, 0x1d, 0x80, cirrus_start_cr1d(val));
    stdvga_crtc_mask(crtc_addr, 0x1b, 0x0d, cirrus_start_cr1b(val));
    return 0;
}

// Select the normal VGA LUT for BIOS palette services.  Return only
// the old selector bit: unrelated cursor controls must not be changed.
int
clext_dac_begin(void)
{
    u8 seqindex = inb(VGAREG_SEQU_ADDRESS);
    u16 crtc = stdvga_get_crtc();
    u8 crindex = inb(crtc);
    u8 lock = stdvga_sequ_read(0x06);
    stdvga_sequ_write(0x06, 0x12);
    int gd5446 = (stdvga_crtc_read(crtc, 0x27) & 0xfc) == 0xb8;
    outb(crindex, crtc);
    int saved = 0;
    if (gd5446) {
        saved = stdvga_sequ_read(0x12) & 2;
        if (saved)
            stdvga_sequ_mask(0x12, 2, 0);
        // On GD5446, DAC state access cancels pending HDR access.
        inb(VGAREG_DAC_STATE);
    }
    stdvga_sequ_write(0x06, lock);
    outb(seqindex, VGAREG_SEQU_ADDRESS);
    return saved;
}

void
clext_dac_end(int saved)
{
    if (!saved)
        return;
    u8 seqindex = inb(VGAREG_SEQU_ADDRESS);
    u8 lock = stdvga_sequ_read(0x06);
    stdvga_sequ_write(0x06, 0x12);
    stdvga_sequ_mask(0x12, 2, saved);
    stdvga_sequ_write(0x06, lock);
    outb(seqindex, VGAREG_SEQU_ADDRESS);
}

// VBE/PM monitor states are separate from GRE[4:3] system suspend.
// GD5446 TRM 7.4, 8.24, 9.10 and appendix C3. The fork's revision B
// profile has a non-prefetchable memory BAR0, unlike the older profiles.
// Return -1 for an unsupported controller or unsuccessful write.
int
clext_dpms(int state)
{
    int bdf = GET_GLOBAL(VgaBDF);
    if (!CONFIG_VGA_PCI || bdf < 0
        || pci_config_readw(bdf, PCI_VENDOR_ID) != PCI_VENDOR_ID_CIRRUS
        || pci_config_readw(bdf, PCI_DEVICE_ID) != PCI_DEVICE_ID_CIRRUS_5446
        || (pci_config_readl(bdf, PCI_BASE_ADDRESS_0) & 0x0f))
        return -1;

    u8 seqindex = inb(VGAREG_SEQU_ADDRESS);
    u8 grindex = inb(VGAREG_GRDC_ADDRESS);
    u16 crtc = stdvga_get_crtc();
    u8 crindex = inb(crtc);
    u8 lock = stdvga_sequ_read(0x06);
    stdvga_sequ_write(0x06, 0x12);

    int ret = -1;
    if ((stdvga_crtc_read(crtc, 0x27) & 0xfc) != 0xb8)
        goto done;

    u8 old = stdvga_grdc_read(0x0e);
    if (state == -1) {
        switch (old & 6) {
        case 0: ret = 0; break;
        case 2: ret = 1; break;
        case 4: ret = 2; break;
        case 6: ret = 4; break;
        }
    } else {
        u8 sync;
        switch (state) {
        case 0: sync = 0; break;
        case 1: sync = 2; break;
        case 2: sync = 4; break;
        case 4: sync = 6; break;
        default: goto done;
        }
        stdvga_grdc_write(0x0e, (old & ~6) | sync);
        if ((stdvga_grdc_read(0x0e) & 6) == sync)
            ret = state;
        else
            stdvga_grdc_write(0x0e, old);
    }

done:
    outb(crindex, crtc);
    outb(grindex, VGAREG_GRDC_ADDRESS);
    stdvga_sequ_write(0x06, lock);
    outb(seqindex, VGAREG_SEQU_ADDRESS);
    return ret;
}

int
clext_save_restore(int cmd, u16 seg, void *data)
{
    if (cmd & SR_REGISTERS)
        return -1;
    if (!(cmd & SR_DAC) || !(cmd & (SR_SAVE | SR_RESTORE)))
        return stdvga_save_restore(cmd, seg, data);
    int saved = clext_dac_begin();
    int ret = stdvga_save_restore(cmd, seg, data);
    clext_dac_end(saved);
    return ret;
}


/****************************************************************
 * Mode setting
 ****************************************************************/

static void
cirrus_switch_mode_setregs(u16 *data, u16 port)
{
    for (;;) {
        u16 val = GET_GLOBAL(*data);
        if (val == 0xffff)
            return;
        outw(val, port);
        data++;
    }
}

static int
cirrus_switch_mode(struct cirrus_mode_s *table, int flags)
{
    u8 hdr = GET_GLOBAL(table->hidden_dac);
    u8 mask = 0xff;
    // Unlock Cirrus extensions before identifying the controller.
    stdvga_sequ_write(0x06, 0x12);
    int gd5446 = (stdvga_crtc_read(stdvga_get_crtc(), 0x27) & 0xfc)
        == 0xb8;

    if (flags & MF_NOPALETTE) {
        // Cancel pending HDR access without changing the DAC index.
        inb(gd5446 ? VGAREG_DAC_STATE : VGAREG_DAC_WRITE_ADDRESS);
        mask = stdvga_pelmask_read();
    }
    stdvga_attrindex_write(0x00);
    cirrus_switch_mode_setregs(GET_GLOBAL(table->seq), VGAREG_SEQU_ADDRESS);
    cirrus_switch_mode_setregs(GET_GLOBAL(table->graph), VGAREG_GRDC_ADDRESS);
    cirrus_switch_mode_setregs(GET_GLOBAL(table->crtc), stdvga_get_crtc());

    // SR12[1:0]: select the normal LUT and disable the graphics cursor
    // on every Cirrus generation before loading a standard VGA palette.
    // Preserve other older-chip attributes; keep the GD5446 size reset.
    stdvga_sequ_mask(0x12, gd5446 ? 0x83 : 0x03, 0);
    if (gd5446)
        hdr = cirrus_mode_hdr(hdr, !!(flags & MF_LEGACY));
    // Cancel pending HDR access without changing the palette write index.
    // GD5446 TRM 8.37: four successive mask reads select HDR.
    inb(gd5446 ? VGAREG_DAC_STATE : VGAREG_DAC_WRITE_ADDRESS);
    stdvga_pelmask_read();
    stdvga_pelmask_read();
    stdvga_pelmask_read();
    stdvga_pelmask_read();
    stdvga_pelmask_write(hdr);
    inb(gd5446 ? VGAREG_DAC_STATE : VGAREG_DAC_WRITE_ADDRESS);
    stdvga_pelmask_write(mask);

    u8 memmodel = GET_GLOBAL(table->info.memmodel);
    u8 on = 0;
    if (memmodel == MM_PLANAR)
        on = 0x41;
    else if (memmodel != MM_TEXT)
        on = 0x01;
    stdvga_attr_mask(0x10, 0x01, on);
    // Leave the display disabled until the caller has loaded its palette.
    return gd5446 && hdr == 0xf0;
}

static void
cirrus_enable_16k_granularity(void)
{
    stdvga_grdc_mask(0x0b, 0x00, 0x20);
}

static void
cirrus_clear_vram(u16 fill)
{
    cirrus_enable_16k_granularity();
    int count = GET_GLOBAL(VBE_total_memory) / (16 * 1024);
    int i;
    for (i=0; i<count; i++) {
        stdvga_grdc_write(0x09, i);
        memset16_far(SEG_GRAPH, 0, fill, 16 * 1024);
    }
    stdvga_grdc_write(0x09, 0x00);
}

int
clext_set_mode(struct vgamode_s *vmode_g, int flags)
{
    // Match the framebuffer availability reported by VBE mode information.
    if ((flags & MF_LINEARFB) && !GET_GLOBAL(VBE_framebuffer))
        return VBE_RETURN_STATUS_FAILED;

    if (!is_cirrus_mode(vmode_g)) {
        // GD5446 TRM 8.13: keep MMIO out of the legacy VGA aperture.
        // Preserve DRAM bank configuration and unrelated control bits.
        stdvga_sequ_write(0x06, 0x12);
        if ((stdvga_crtc_read(stdvga_get_crtc(), 0x27) & 0xfc) == 0xb8)
            stdvga_sequ_mask(0x17, 0x44, 0);
        cirrus_switch_mode(&mode_switchback, flags);
        dprintf(1, "cirrus mode switch regular\n");
        return stdvga_set_mode(vmode_g, flags);
    }
    if (!cirrus_mode_fits(vmode_g))
        return VBE_RETURN_STATUS_FAILED;
    struct cirrus_mode_s *table_g = container_of(
        vmode_g, struct cirrus_mode_s, info);
    // Extended Cirrus modes use the color CRTC and A000 graphics aperture.
    // Select the color I/O range even when returning from legacy mode 7.
    stdvga_misc_mask(0, 1);
    int mixed_rgb555 = cirrus_switch_mode(table_g, flags);
    if (GET_GLOBAL(vmode_g->memmodel) == MM_PACKED && !(flags & MF_NOPALETTE)) {
        stdvga_set_packed_palette();
        if (flags & MF_GRAYSUM)
            stdvga_perform_gray_scale_summing(0, 256);
    }
    if (!(flags & MF_LINEARFB))
        cirrus_enable_16k_granularity();
    if (!(flags & MF_NOCLEARMEM))
        // Preserve legacy white fill without setting the mixed-mode tag.
        cirrus_clear_vram(cirrus_mode_clear_word(!!(flags & MF_LEGACY),
                                                mixed_rgb555));
    // Mode tables blank via SR01[5] while programming. Enable both
    // sequencer output and attribute-controller palette access at the end.
    stdvga_sequ_mask(0x01, 0x20, 0);
    stdvga_attrindex_write(0x20);
    return 0;
}


/****************************************************************
 * extbios
 ****************************************************************/

static void
clext_101280(struct bregs *regs)
{
    u8 v = stdvga_crtc_read(stdvga_get_crtc(), 0x27);
    // GD5446 TRM 8.36: CR27[7:2] is the device ID; [1:0] is reserved.
    switch (v & 0xfc) {
    case 0x8c: // CL-GD5422
        regs->ax = 0x0013;
        break;
    case 0x94: // CL-GD5424 (Alpine TRM, Appendix E1, 3.2.1)
        regs->ax = 0x0014;
        break;
    case 0x90: // CL-GD5426
        regs->ax = 0x0015;
        break;
    case 0x98: // CL-GD5428
        regs->ax = 0x0018;
        break;
    case 0xa0: // CL-GD5430
        regs->ax = 0x0032;
        break;
    case 0xb8: // CL-GD5446
        regs->ax = 0x0039;
        break;
    default:
        regs->ax = 0x00ff;
        break;
    }
    regs->bx = 0x00;
    return;
}

static void
clext_101281(struct bregs *regs)
{
    // XXX
    regs->ax = 0x0100;
}

static void
clext_101282(struct bregs *regs)
{
    regs->al = stdvga_crtc_read(stdvga_get_crtc(), 0x27) & 0x03;
    regs->ah = 0xAF;
}

static void
clext_101285(struct bregs *regs)
{
    regs->al = GET_GLOBAL(VBE_total_memory) / (64*1024);
}

static void
clext_10129a(struct bregs *regs)
{
    regs->ax = 0x4060;
    regs->cx = 0x1132;
}

extern void a0h_callback(void);
ASM16(
    // fatal: not implemented yet
    "a0h_callback:"
    "cli\n"
    "hlt\n"
    "lretw");

static void
clext_1012a0(struct bregs *regs)
{
    struct vgamode_s *table_g = clext_find_mode(regs->al & 0x7f);
    regs->ah = (table_g ? 1 : 0);
    regs->bx = (u32)a0h_callback;
    regs->ds = regs->si = regs->es = regs->di = 0xffff;
}

static void
clext_1012a1(struct bregs *regs)
{
    regs->bx = 0x0e00; // IBM 8512/8513, color
}

static void
clext_1012a2(struct bregs *regs)
{
    regs->al = 0x07; // HSync 31.5 - 64.0 kHz
}

static void
clext_1012ae(struct bregs *regs)
{
    regs->al = 0x01; // High Refresh 75Hz
}

static void
clext_1012XX(struct bregs *regs)
{
    debug_stub(regs);
}

void
clext_1012(struct bregs *regs)
{
    switch (regs->bl) {
    case 0x80: clext_101280(regs); break;
    case 0x81: clext_101281(regs); break;
    case 0x82: clext_101282(regs); break;
    case 0x85: clext_101285(regs); break;
    case 0x9a: clext_10129a(regs); break;
    case 0xa0: clext_1012a0(regs); break;
    case 0xa1: clext_1012a1(regs); break;
    case 0xa2: clext_1012a2(regs); break;
    case 0xae: clext_1012ae(regs); break;
    default:   clext_1012XX(regs); break;
    }
}


/****************************************************************
 * init
 ****************************************************************/

static int
cirrus_check(void)
{
    stdvga_sequ_write(0x06, 0x92);
    return stdvga_sequ_read(0x06) == 0x12;
}

static u8
cirrus_get_memsize(void)
{
    // get DRAM band width
    u8 v = stdvga_sequ_read(0x0f);
    u8 x = (v >> 3) & 0x03;
    if (x == 0x03 && v & 0x80)
        // 4MB
        return 0x40;
    return 0x04 << x;
}

int
clext_setup(void)
{
    int ret = stdvga_setup();
    if (ret)
        return ret;

    dprintf(1, "cirrus init\n");
    if (!cirrus_check()) {
        error_printf("Cirrus: extended sequencer unlock failed\n");
        return -1;
    }
    dprintf(1, "cirrus init 2\n");

    // memory setup
    stdvga_sequ_write(0x0a, stdvga_sequ_read(0x0f) & 0x18);
    // set vga mode
    stdvga_sequ_write(0x07, 0x00);
    // reset bitblt
    stdvga_grdc_write(0x31, 0x04);
    stdvga_grdc_write(0x31, 0x00);

    if (GET_GLOBAL(HaveRunInit))
        return 0;

    u32 lfb_addr = 0;
    int bdf = GET_GLOBAL(VgaBDF);
    if (CONFIG_VGA_PCI && bdf >= 0) {
        // Read the assigned BAR without probing or changing PCI decoding.
        u16 device = pci_config_readw(bdf, PCI_DEVICE_ID);
        u8 chip = stdvga_crtc_read(stdvga_get_crtc(), 0x27);
        if (cirrus_gd5446_identity_matches(device, chip))
            lfb_addr = cirrus_pci_framebuffer(
                pci_config_readw(bdf, PCI_VENDOR_ID), device,
                pci_config_readw(bdf, PCI_CLASS_DEVICE),
                pci_config_readb(bdf, PCI_HEADER_TYPE),
                pci_config_readw(bdf, PCI_COMMAND),
                pci_config_readl(bdf, PCI_BASE_ADDRESS_0));
        else
            warn_printf("Cirrus PCI: GD5446 identity mismatch\n");
        if (!lfb_addr)
            warn_printf("Cirrus PCI: framebuffer unavailable; using banked VGA\n");
    }
    SET_VGA(VBE_framebuffer, lfb_addr);
    u16 totalmem = cirrus_get_memsize();
    SET_VGA(VBE_total_memory, totalmem * 64 * 1024);
    SET_VGA(VBE_win_granularity, 16);
    dprintf(1, "Cirrus: CR27=%02x PCI BDF=%x VRAM=%u KiB LFB=%x\n",
            stdvga_crtc_read(stdvga_get_crtc(), 0x27), bdf,
            (u32)totalmem * 64, lfb_addr);

    // Publish only an EDID actually returned by the connected monitor.
    if ((stdvga_crtc_read(stdvga_get_crtc(), 0x27) & 0xfc) == 0xb8) {
        u8 edid[128];
        int i;
        if (!clext_ddc_read(edid)) {
            for (i = 0; i < sizeof(edid); i++)
                SET_VGA(VBE_edid[i], edid[i]);
        }
    }

    return 0;
}
