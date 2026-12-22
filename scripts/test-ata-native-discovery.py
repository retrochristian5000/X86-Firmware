#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test PCI IDE channel discovery and EDD direct-access data."""
from pathlib import Path
import subprocess
import tempfile
import os

root = Path(__file__).resolve().parents[1]
ata = (root/"src/hw/ata.c").read_text()
block = (root/"src/block.c").read_text()
start = ata.index("static void\ninit_pciata(")
end = ata.index("static void\nfound_genericata(", start)
dstart = block.index("static int\nfill_ata_edd(")
dend = block.index("// Fill Extended Disk Drive", dstart)
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_ATA 1
#define CONFIG_ATA_DMA 1
#define CONFIG_ATA_PIO32 1
#ifndef CONFIG_AMI_BIOS_EXTENSIONS
#define CONFIG_AMI_BIOS_EXTENSIONS 1
#endif
#define PCI_INTERRUPT_LINE 0x3c
#define PCI_COMMAND 4
#define PCI_COMMAND_IO 1
#define PCI_COMMAND_MASTER 4
#define PCI_BASE_ADDRESS_0 0x10
#define PCI_BASE_ADDRESS_1 0x14
#define PCI_BASE_ADDRESS_2 0x18
#define PCI_BASE_ADDRESS_3 0x1c
#define PCI_BASE_ADDRESS_4 0x20
#define PCI_BASE_ADDRESS_SPACE_IO 1
#define PORT_ATA1_CMD_BASE 0x1f0
#define PORT_ATA1_CTRL_BASE 0x3f4
#define PORT_ATA2_CMD_BASE 0x170
#define PORT_ATA2_CTRL_BASE 0x374
#define IRQ_ATA1 14
#define IRQ_ATA2 15
#define dprintf(...) ((void)0)
struct pci_device {u16 bdf;};
static u32 bars[5], mask, bases[2], controls[2], irqs[2], masters[2];
static u8 pci_config_readb(u16 bdf,u32 reg){
    assert(bdf==9&&reg==PCI_INTERRUPT_LINE);return 11;
}
static u32 pci_config_readl(u16 bdf,u32 reg){
    assert(bdf==9&&reg==PCI_BASE_ADDRESS_4);return bars[4]|1;
}
static u16 pci_config_readw(u16 bdf,u32 reg){
    assert(bdf==9&&reg==PCI_COMMAND);return 5;
}
static u16 pci_enable_iobar(struct pci_device*p,u32 reg){
    assert(p->bdf==9);u32 val=bars[(reg-0x10)/4];
    return val>0xffff?0:val;
}
static int ata_bmdma_base_valid(u32 base){return base&&base<=0xfff0&&!(base&15);}
static void pci_enable_busmaster(struct pci_device*p){assert(p->bdf==9);}
static void init_controller(struct pci_device*p,int c,u32 irq,u32 base,u32 ctrl,u32 master){
    assert(p->bdf==9&&c>=0&&c<=1&&!(mask&(1u<<c)));
    mask|=1u<<c;bases[c]=base;controls[c]=ctrl;irqs[c]=irq;masters[c]=master;
}
#define GET_FLATPTR(x) (x)
#define GET_GLOBALFLAT(x) (x)
#define SET_LOW(a,b) ((a)=(b))
#define SEG_LOW 0x9000
#define SEGOFF(seg,off) ((struct segoff_s){.segoff=0x90001234})
#define ATA_CB_DC 2
#define ATA_CB_DH_DEV0 0xa0
#define ATA_CB_DH_DEV1 0xb0
#define ATA_CB_DH_LBA 0x40
#define DTYPE_ATA_ATAPI 2
#define TRANSLATION_NONE 0
#define TRANSLATION_HOST 1
#define TRANSLATION_LBA 2
#define TRANSLATION_RECHS 3
#define EDD_ISA 1
#define EDD_PCI 2
#define EDD_ATA 0x10
#define EDD_ATAPI 0x30
#define DISK_RET_EPARAM 1
#define container_of(p,t,m) ((t*)((char*)(p)-offsetof(t,m)))
struct drive_s {u8 type,translation;};
struct ata_channel_s {u16 iobase1,iobase2;u8 irq,chanid;int pci_bdf;};
struct atadrive_s {struct drive_s drive;struct ata_channel_s *chan_gf;u8 slave,packet_irq_drq;};
struct dpte_s {u16 iobase1,iobase2;u8 prefix,unused,irq,blkcount,dma,pio;u16 options,reserved;u8 revision,checksum;};
struct segoff_s {u32 segoff;};
static struct dpte_s table;
static struct dpte_s *ata_dpte_slot(struct drive_s*d){(void)d;return &table;}
static u8 checksum_far(u16 seg,void*p,unsigned n){
    assert(seg==SEG_LOW);u8 sum=0;for(unsigned i=0;i<n;i++)sum+=((u8*)p)[i];return sum;
}
static u32 edd_pci_path(u16 bdf,u8 channel){return ((u32)channel<<24)|bdf;}
static u32 pointer, path;static u8 iface;
static int fill_generic_edd(struct segoff_s e,struct drive_s*d,u32 p,u8 i,u32 f,u32 dev){
    (void)e;(void)d;(void)dev;pointer=p;iface=i;path=f;return 0;
}
"""
check = r"""
int main(void){
    struct pci_device p={9};
    bars[4]=0xc000;
    mask=0;init_pciata(&p,0x80);
    assert(mask==3&&bases[0]==0x1f0&&controls[0]==0x3f4&&irqs[0]==14);
    assert(bases[1]==0x170&&controls[1]==0x374&&irqs[1]==15);
    assert(masters[0]==0xc000&&masters[1]==0xc008);
    bars[0]=0;bars[1]=0x304;bars[2]=0x310;bars[3]=0x320;
    mask=0;init_pciata(&p,0x85);
    assert(mask==2&&bases[1]==0x310&&controls[1]==0x320&&irqs[1]==11);
    assert(masters[1]==0xc008);
    mask=0;init_pciata(&p,0x81);assert(mask==2&&irqs[1]==15);
    bars[0]=0xfffc;mask=0;init_pciata(&p,0x85);assert(mask==2);
    bars[0]=0x200;bars[1]=0x208;bars[2]=0;mask=0;init_pciata(&p,0x85);
    assert(mask==1&&irqs[0]==11&&masters[0]==0xc000);
    bars[1]=0x204;mask=0;init_pciata(&p,0x85);assert(mask==0);
    struct ata_channel_s chan={.iobase1=0x310,.iobase2=0x320,.irq=11,.chanid=1,.pci_bdf=9};
    struct atadrive_s disk={.chan_gf=&chan};
    struct segoff_s e={0};
    assert(!fill_ata_edd(e,&disk.drive));
    assert(pointer==0x90001234&&table.irq==11&&table.iobase2==0x322);
    assert(table.unused==(CONFIG_AMI_BIOS_EXTENSIONS?0:0xcb));
    assert(!checksum_far(SEG_LOW,&table,16));
    struct dpte_s saved=table;
    for(unsigned irq=16;irq<256;irq++){
        chan.irq=irq;assert(!fill_ata_edd(e,&disk.drive));
        assert(pointer==0xffffffff&&path==0x01000009&&iface==(EDD_PCI|EDD_ATA));
        assert(!memcmp(&table,&saved,sizeof table));
    }
    chan.irq=0;assert(!fill_ata_edd(e,&disk.drive));assert(pointer==0xffffffff);
    chan.irq=15;disk.drive.type=DTYPE_ATA_ATAPI;disk.slave=1;
    assert(!fill_ata_edd(e,&disk.drive));
    assert(pointer!=0xffffffff&&table.irq==15&&table.prefix==0xb0);
    assert(!checksum_far(SEG_LOW,&table,16));
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-ata-native-") as tmp:
    c=Path(tmp)/"test.c";exe=Path(tmp)/"test"
    c.write_text(stub+ata[start:end]+block[dstart:dend]+check)
    for ami in (0,1):
        subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra",
                        "-Werror",f"-DCONFIG_AMI_BIOS_EXTENSIONS={ami}",
                        str(c),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
print("Native ATA independent channels and AMI/EDD DPTE IRQ validation passed")
