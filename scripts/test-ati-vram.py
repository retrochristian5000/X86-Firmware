#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise actual ATI VBE enumeration with emulated VRAM and PCI BARs."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'vgasrc/atiext.c').read_text()
start = source.index('#define ATI_VENDOR_ID')
end = source.index('/****************************************************************', start)
setup = source[source.index('int\nati_setup(void)'):]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define VAR16
#define MM_DIRECT 1
#define MM_PACKED 2
#define MIN(a,b) ((a)<(b)?(a):(b))
#define DIV_ROUND_UP(a,b) (((a)+(b)-1)/(b))
#define GET_GLOBAL(x) (x)
#define SET_VGA(x,y) ((x)=(y))
#define SET_FARVAR(seg,x,y) ((void)(seg),(x)=(y))
#define dprintf(...) ((void)0)
#define CNFG_MEMSIZE 0xf8
#define CONFIG_VGA_PCI 1
#define PCI_VENDOR_ID 0
#define PCI_DEVICE_ID 2
#define PCI_BASE_ADDRESS_0 0x10
#define PCI_BASE_ADDRESS_1 0x14
#define PCI_BASE_ADDRESS_2 0x18
#define PCI_BASE_ADDRESS_SPACE 1
#define PCI_BASE_ADDRESS_SPACE_IO 1
#define PCI_BASE_ADDRESS_MEM_TYPE_MASK 6
#define PCI_BASE_ADDRESS_MEM_MASK (~15u)
#define PCI_BASE_ADDRESS_IO_MASK (~3u)
#define MiB (1024u*1024u)
struct vgamode_s { u8 memmodel; u16 width,height; u8 depth; };
struct generic_svga_mode { u16 mode; struct vgamode_s info; };
static struct generic_svga_mode svga_modes[] = {
    {0x118,{MM_DIRECT,1024,768,24}},
    {0x18c,{MM_DIRECT,2560,1600,32}},
    {0x199,{MM_DIRECT,3840,2160,16}},
    {0x19a,{MM_DIRECT,3840,2160,32}},
    {0x19b,{MM_DIRECT,4096,2160,16}},
    {0x19c,{MM_DIRECT,4096,2160,32}},
    {0x101,{MM_PACKED,640,480,8}},
};
static unsigned svga_mcount=sizeof(svga_modes)/sizeof(*svga_modes);
static struct vgamode_s legacy;
static u32 VBE_total_memory,VBE_framebuffer;
static int VgaBDF=8,HaveRunInit, probed, reads, tables, ddc;
static u16 vendor,device;
static u32 aperture,installed,bar0,bar1;
static int stdvga_setup(void){return 0;}
static struct vgamode_s *stdvga_find_mode(int m){return m==3?&legacy:NULL;}
static void stdvga_list_modes(u16 seg,u16 *d,u16 *last){(void)seg;if(d<last)*d=0xffff;}
static int vga_bpp(struct vgamode_s *m){return m->depth==15?16:m->depth;}
static int stdvga_vram_ratio(struct vgamode_s *m){(void)m;return 1;}
static u16 pci_config_readw(int bdf,int reg){assert(bdf==8);return reg==0?vendor:device;}
static u32 pci_config_readl(int bdf,int reg){
    assert(bdf==8);
    if(reg==PCI_BASE_ADDRESS_0) return probed?~(aperture-1u):bar0;
    if(reg==PCI_BASE_ADDRESS_1) return bar1;
    return 0xe0000000;
}
static void pci_config_writel(int bdf,int reg,u32 val){
    assert(bdf==8&&reg==PCI_BASE_ADDRESS_0);
    if(val==~0u) probed=1; else { assert(val==bar0); probed=0; }
}
static u32 ati_read(u32 reg){assert(reg==CNFG_MEMSIZE);reads++;return installed;}
static void ati_table_setup(void){tables++;}
static void ati_i2c_edid_rage128(void){ddc=1;}
static void ati_i2c_edid_radeon(void){ddc=2;}
"""
checks = r"""
static void run(u16 id,u32 aper,u32 mem,int accepted,int expect_ddc){
    vendor=0x1002;device=id;aperture=aper;installed=mem;
    bar0=0xd0000000;bar1=0x1001;
    ati_io_addr=0; VBE_total_memory=0x40000;
    reads=tables=ddc=probed=0;
    assert(ati_setup()==0);
    assert(!probed);
    assert(!!ati_io_addr==accepted);
    assert(ddc==expect_ddc);
    assert(ati_find_mode(3)==&legacy);
    assert(ati_find_mode(0xffff)==NULL);
    if(accepted){
        assert(VBE_total_memory==ati_vram_limit(id,aper,mem));
        assert(reads==1&&tables==1);
        u16 modes[10]={0};
        ati_list_modes(0,modes,modes+10);
        int j=0;
        for(unsigned i=0;i<svga_mcount;i++){
            struct vgamode_s *m=&svga_modes[i].info;
            u32 bytes=(u32)m->width*m->height*((m->depth+7)/8);
            int fits=m->memmodel==MM_DIRECT&&bytes<=VBE_total_memory;
            assert(!!ati_find_mode(svga_modes[i].mode)==fits);
            if(fits) assert(modes[j++]==svga_modes[i].mode);
        }
        assert(modes[j]==0xffff);
    }
}
int main(void){
    run(ATI_RADEON_QY,128*MiB,16*MiB,1,2);
    assert(VBE_total_memory==16*MiB);
    assert(ati_find_mode(0x199)&&!ati_find_mode(0x19a)&&!ati_find_mode(0x19b));
    run(ATI_RAGE128_PF,64*MiB,16*MiB,1,1);
    assert(VBE_total_memory==16*MiB);
    run(ATI_RAGE128_PF,64*MiB,64*MiB,1,1);
    assert(VBE_total_memory==32*MiB);
    run(ATI_RADEON_QY,128*MiB,64*MiB,1,2);
    assert(ati_find_mode(0x19a)&&ati_find_mode(0x19c));
    run(ATI_RADEON_QY,128*MiB,0,0,0);
    run(ATI_RADEON_QY,128*MiB,~0u,0,0);
    run(0x9999,128*MiB,16*MiB,0,0);
    assert(reads==0&&tables==0);
    vendor=0x1234;device=ATI_RADEON_QY; assert(ati_setup()==0 && reads==0);
    vendor=0x1002;bar1=0;assert(ati_setup()==0 && reads==0);
    return 0;
}
"""
# The firmware's mode logic is compiled against mocked register access,
# not a reimplementation. The 128 MiB PCI aperture/16 MiB VRAM is the
# actual QEMU RV100 default, not a fabricated physical board size.
with tempfile.TemporaryDirectory(prefix='ati-vram-') as tmp:
    path = Path(tmp)
    (path/'test.c').write_text(stub+source[start:end]+setup+checks)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',
                    '-Wno-unused-variable',str(path/'test.c'),'-o',str(path/'test')],check=True)
    subprocess.run([str(path/'test')],check=True)
print('ATI RV100/Rage 128 VRAM, PCI identity and VBE mode bounds passed')
