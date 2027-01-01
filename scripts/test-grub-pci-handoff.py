#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Compile the pinned GRUB producer and SeaBIOS consumer with simulated PCI."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
grub = Path(os.environ.get("WHP_GRUB_SOURCE", root / "toolchains/grub"))
g = (grub / "grub-core/loader/i386/multiboot_mbi.c").read_text()
p = (root / "src/fw/multiboot.c").read_text()
c = (root / "src/hw/pcidevice.c").read_text()
producer = g[g.index("#define WHP_PCI_HANDOFF_SIZE"):
             g.index("#endif\n\ngrub_err_t\ngrub_multiboot_make_mbi")]
consumer = p[p.index("static int\nmultiboot_pci_bitmap_maxbus"):
             p.index("\nint\nmultiboot_pci_maxbus")]
# Match the real enumeration loop and exercise the boundary with simulated
# live devices. A hint may extend the probe, but may not fabricate devices.
condition = c[c.index("while (bus < 0xff") + 6:c.index(" {\n        bus++;", c.index("while (bus < 0xff"))]
stub = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t grub_uint8_t, u8;
typedef uint32_t grub_pci_id_t;
typedef struct {int bus;} grub_pci_device_t;
typedef int grub_err_t;
typedef void *grub_relocator_chunk_t;
#define GRUB_ERR_NONE 0
#define MULTIBOOT_MOD_ALIGN 4096
#define GRUB_RELOCATOR_PREFERENCE_NONE 0
#define grub_memset memset
#define grub_memcpy memcpy
static int whp_pci_requested, whp_pci_added, grub_multiboot_relocator;
static unsigned char snapshot[40];
static int allocated, records;
static int grub_pci_get_bus(grub_pci_device_t d) {return d.bus;}
static int grub_relocator_alloc_chunk_align(int r,void **p,unsigned lo,unsigned hi,
    unsigned size,unsigned a,int pref,int avoid) {
    (void)r;(void)hi;(void)pref;
    assert(lo==0x100000 && size==40 && a==4096 && avoid==1);
    *p=snapshot;allocated++;return 0;
}
static void *get_virtual_current_address(void *p){return p;}
static unsigned get_physical_target_address(void *p){assert(p==snapshot);return 0x200000;}
static void grub_pci_iterate(int (*callback)(grub_pci_device_t,grub_pci_id_t,void*),void *arg){
    callback((grub_pci_device_t){0},0x56781234,arg);
    callback((grub_pci_device_t){128},0x12348086,arg);
    callback((grub_pci_device_t){255},0xffff8086,arg);
    callback((grub_pci_device_t){254},0x1234ffff,arg);
    callback((grub_pci_device_t){253},0x12340000,arg);
    callback((grub_pci_device_t){256},0x12348086,arg);
}
static int grub_multiboot_add_module(unsigned p,unsigned bytes,int argc,char **argv){
    assert(p==0x200000 && bytes==40 && argc==1 && !strcmp(argv[0],"name=etc/whp-pci-buses"));
    records++;return 0;
}
'''
checks = r'''
static int scan(int hinted_bus, int *highest) {
    int bus=-1, MaxPCIBus=0, rootbuses=0, extraroots=0, reads=0;
    while CONDITION {
        bus++; reads++;
        // Real discovery sees bus 0 and 128, but bus 255 disappeared.
        if (bus==0 || bus==128) MaxPCIBus=bus;
    }
    *highest=MaxPCIBus;return reads;
}
int main(void) {
    assert(!whp_add_pci_handoff() && !allocated);
    whp_pci_requested=1;
    assert(!whp_add_pci_handoff() && allocated==1 && records==1);
    assert(!whp_add_pci_handoff() && allocated==1 && records==1);
    assert(snapshot[8]==1 && snapshot[24]==1 && snapshot[39]==128);
    assert(multiboot_pci_bitmap_maxbus(snapshot,40)==255);
    assert(multiboot_pci_bitmap_maxbus(snapshot,39)==-1);
    assert(multiboot_pci_bitmap_maxbus(0,40)==-1);
    snapshot[4]=2;assert(multiboot_pci_bitmap_maxbus(snapshot,40)==-1);
    snapshot[4]=1;snapshot[6]=1;assert(multiboot_pci_bitmap_maxbus(snapshot,40)==-1);
    snapshot[6]=0;int high;
    assert(scan(-1,&high)==1 && high==0);
    assert(scan(multiboot_pci_bitmap_maxbus(snapshot,40),&high)==256 && high==128);
    memset(snapshot+8,0,32);assert(multiboot_pci_bitmap_maxbus(snapshot,40)==-1);
    return 0;
}
'''.replace("CONDITION", condition)
with tempfile.TemporaryDirectory() as work:
    src=Path(work)/"test.c"; exe=Path(work)/"test"
    src.write_text(stub+producer+consumer+checks)
    subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror",str(src),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print("12 GRUB PCI producer, record validation, opt-in and live scan checks passed")
