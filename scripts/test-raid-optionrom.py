#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise PCI expansion-ROM selection and the real ATA class filter."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/optionroms.c").read_text()
header = (root / "src/std/optionrom.h").read_text()
ata = (root / "src/hw/ata.c").read_text()
pci = (root / "src/hw/pcidevice.h").read_text()
pcic = (root / "src/hw/pcidevice.c").read_text()
dispatch = pcic[pcic.index("int pci_init_device("):
                pcic.index("struct pci_device *\npci_find_init_device(")]
ids = (root / "src/hw/pci_ids.h").read_text()
structs = header[header.index("#define OPTION_ROM_SIGNATURE"):
                 header.index("#define OPTION_ROM_ALIGN")]
structs += "\n#define PCIROM_CODETYPE_X86 0\n"
helpers = source[source.index("static u32\nrom_image_size("):
                 source.index("// Check the copied image once")]
helpers += source[source.index("static int\nrom_has_range("):
                  source.index("static struct pnp_data *\nget_pnp_at(")]
helpers += source[source.index("static struct pci_data *\nget_pci_rom("):
                  source.index("/*\n * A PCI Cirrus VGA override")]
mapper = source[source.index("static struct rom_header *\nmap_pcirom("):
                source.index("static int boot_irq_captured(")]
# Simulate the platform MMIO mapping without mapping arbitrary host addresses.
assert "struct rom_header *rom = (void*)orig;" in mapper
mapper = mapper.replace("struct rom_header *rom = (void*)orig;",
                        "struct rom_header *rom = map_window(orig);")
table = ata[ata.index("static const struct pci_device_id pci_ata_tbl[]"):
            ata.index("// Locate and init ata controllers.")]
table_defs = pci[pci.index("#define PCI_ANY_ID"):pci.index("void pci_probe_devices")]
id_defs = "\n".join(re.search(r"^#define\s+" + name + r"\s+[^\n]+", ids, re.M).group(0)
                   for name in ("PCI_VENDOR_ID_ATI", "PCI_CLASS_STORAGE_IDE",
                                "PCI_CLASS_STORAGE_SATA", "PCI_CLASS_STORAGE_RAID"))
stub = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define PACKED __attribute__((packed))
#define dprintf(...) ((void)0)
#define warn_printf(...) ((void)0)
#define error_printf(...) ((void)0)
#define PCI_HEADER_TYPE_NORMAL 0
#define PCI_ROM_ADDRESS 0x30
#define PCI_ROM_ADDRESS_ENABLE 1u
#define PCI_ROM_ADDRESS_MASK 0xfffff800u
#define PCI_COMMAND 4
#define PCI_COMMAND_MEMORY 2
struct pci_device { u16 vendor,device,bdf,class; u8 header_type; };
static u8 window[2048];
static const u32 BAR=0x20000000;
static u32 bar, sizing;
static u16 command;
static int refuse_memory, refuse_rom, bar_writes, command_writes, copies;
static u32 pci_config_readl(u16 bdf,u32 reg) {
    assert(bdf==0x28 && reg==PCI_ROM_ADDRESS);
    return bar==0xfffffffe ? sizing : bar;
}
static u16 pci_config_readw(u16 bdf,u32 reg) {
    assert(bdf==0x28 && reg==PCI_COMMAND);
    return command;
}
static void pci_config_writel(u16 bdf,u32 reg,u32 val) {
    assert(bdf==0x28 && reg==PCI_ROM_ADDRESS);
    bar_writes++;
    if(val==(BAR|1)) assert(command & PCI_COMMAND_MEMORY);
    bar=refuse_rom && val==(BAR|1) ? BAR : val;
}
static void pci_config_writew(u16 bdf,u32 reg,u16 val) {
    assert(bdf==0x28 && reg==PCI_COMMAND);
    assert(!(val&4)); // never enable bus mastering just to read a ROM
    command_writes++;
    command=refuse_memory ? val & ~PCI_COMMAND_MEMORY : val;
}
static struct rom_header *map_window(u32 addr) {
    assert(addr==BAR && bar==(BAR|1) && (command&PCI_COMMAND_MEMORY));
    return (void*)window;
}
static struct rom_header *copy_rom(struct rom_header *r) {
    assert(command&PCI_COMMAND_MEMORY);
    copies++; return r;
}
static int generic, compatible;
static void found_genericata(struct pci_device*p,void*a) {(void)p;(void)a;generic++;}
static void found_compatibleahci(struct pci_device*p,void*a) {(void)p;(void)a;compatible++;}
'''
checks = r'''
static struct pci_device dev={0x1002,0x4392,0x28,PCI_CLASS_STORAGE_RAID,0};
static struct pci_data *image(unsigned off,u16 vendor,u16 device,u8 revision,u8 type) {
    struct rom_header *rom=(void*)(window+off);
    memset(rom,0,512); rom->signature=OPTION_ROM_SIGNATURE;
    rom->size=1; rom->pcioffset=0x20;
    struct pci_data *p=(void*)(window+off+0x20);
    p->signature=PCI_ROM_SIGNATURE; p->vendor=vendor;p->device=device;
    p->drevision=revision;p->dlen=revision>=3?0x1c:0x18;
    p->type=type;p->ilen=1;p->indicator=0x80;
    return p;
}
static void list(struct pci_data *p,u16 first,u16 second) {
    p->vitaldata=0x40;
    u8 *d=(u8*)p+p->vitaldata;
    d[0]=first&255;d[1]=first>>8;d[2]=second&255;d[3]=second>>8;
    d[4]=d[5]=0;
}
static struct rom_header *map(void) {
    struct rom_header *r=map_pcirom(&dev);
    assert(bar==BAR && command==0 && !dev.header_type);
    return r;
}
static void reset(void) {
    bar=BAR;sizing=0xfffff800;command=0;
    refuse_memory=refuse_rom=bar_writes=command_writes=copies=0;
    memset(window,0,sizeof(window));
}
static void probe_ata(void) {
    pci_init_device(pci_ata_tbl, &dev, NULL);
}
int main(void) {
    reset();image(0,dev.vendor,dev.device,0,0);
    assert(map()==(void*)window && copies==1 && command_writes==2);
    reset();struct pci_data *p=image(0,dev.vendor,0x4391,3,0);
    list(p,0x4393,dev.device);
    assert(map()==(void*)window && copies==1);
    assert(raid_pci_rom_matches((void*)window,512,&dev));
    reset();p=image(0,dev.vendor,0x4391,2,0);list(p,dev.device,0);
    assert(!map()&&!copies);
    reset();p=image(0,0x1234,dev.device,3,0);list(p,dev.device,0);
    assert(!map() && !raid_pci_rom_matches((void*)window,512,&dev));
    reset();p=image(0,dev.vendor,0x4391,3,0);p->vitaldata=1;
    assert(!map());
    reset();p=image(0,dev.vendor,0x4391,3,0);p->vitaldata=478;
    window[510]=dev.device&255;window[511]=dev.device>>8;
    assert(!map()); // matching entry but no terminator in image
    reset();p=image(0,dev.vendor,0x4391,3,0);p->vitaldata=480;
    window[512]=dev.device&255;window[513]=dev.device>>8;
    assert(!map()); // cannot read the next image
    reset();p=image(0,dev.vendor,0x4391,3,0);list(p,dev.device,0);p->dlen=0x18;
    assert(!map());
    reset();p=image(0,dev.vendor,0x4391,3,0);list(p,0,dev.device);
    assert(!map());
    reset();p=image(0,dev.vendor,dev.device,3,3);p->indicator=0;
    p=image(512,dev.vendor,0x4391,3,0);list(p,dev.device,0);
    assert(map()==(void*)(window+512));
    reset();image(0,dev.vendor,dev.device,3,3);
    assert(!map() && !raid_pci_rom_matches((void*)window,512,&dev));
    reset();image(0,dev.vendor,dev.device,3,0);refuse_memory=1;
    assert(!map() && !copies && command_writes==2);
    reset();image(0,dev.vendor,dev.device,3,0);refuse_rom=1;
    assert(!map() && !copies && command_writes==2);
    reset();image(0,dev.vendor,dev.device,3,0);command=2;
    assert(map_pcirom(&dev)==(void*)window && command==2 && !command_writes);
    reset();sizing=0;
    assert(!map() && !command_writes);
    reset();bar=UINT32_MAX;
    assert(!map_pcirom(&dev) && !bar_writes && !command_writes);
    dev.device=0x4391;probe_ata();assert(!generic&&!compatible);
    dev.class=PCI_CLASS_STORAGE_SATA;probe_ata();assert(compatible==1&&!generic);
    dev.class=PCI_CLASS_STORAGE_IDE;probe_ata();assert(generic==1&&compatible==1);
    puts("PCI RAID ROM device lists, BAR restore and ATA class routing: 19 cases passed");
}
'''
with tempfile.TemporaryDirectory(prefix="seabios-raid-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(id_defs + stub + structs + helpers + table_defs + dispatch + table + mapper + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra",
                    "-Werror", "-Wno-sign-compare", "-fsanitize=undefined",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=10)
