#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test LILO's 30-byte EDD record and larger Linux/EDD result buffers."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/block.c").read_text()
start = source.index("// flags for bus_iface field in fill_generic_edd()")
end = source.index("// Build an EDD", start)
disk = (root/"src/std/disk.h").read_text()
table = disk[disk.index("struct int13dpt_s {"):disk.index("// Floppy info")]
stub = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define PACKED __attribute__((packed))
#define DISK_RET_SUCCESS 0
#define DISK_RET_EPARAM 1
#define SEG_BIOS 0xf000
#define DEBUG_HDL_13 0
#define dprintf(...) ((void)0)
struct segoff_s { union { struct { u16 offset, seg; }; u32 segoff; }; };
struct drive_s { u8 type; struct { u16 cylinder, head, sector; } pchs; u64 sectors; u16 blksize; };
static u8 memory[65536];
#define GET_FLATPTR(x) (x)
#define GET_FARVAR(seg,field) (*(__typeof__(field)*)(memory+(uintptr_t)&(field)))
#define SET_FARVAR(seg,field,value) do { __typeof__(field) v=(value); memcpy(memory+(uintptr_t)&(field), &v, sizeof(v)); } while (0)
static int legacy_buffer_fits(unsigned off, unsigned length) { return length <= 65536u-off; }
static void memcpy_far(u16 seg, void *dest, u16 srcseg, const void *src, unsigned count) {
    assert(seg==0x1000 && srcseg==SEG_BIOS);
    memcpy(memory+(uintptr_t)dest, src, count);
}
static u8 checksum_far(u16 seg, const void *ptr, unsigned n) {
    assert(seg==0x1000);
    u8 sum=0;
    while(n--) sum+=memory[(uintptr_t)ptr++];
    return sum;
}
'''
checks = r'''
static struct drive_s drive = {1,{64,16,63},64ULL*16*63,512};
static void test(unsigned size, unsigned offset, u32 dpte, u8 iface, unsigned used, int success) {
    memset(memory,0xa5,sizeof(memory));
    if(offset<65535) memcpy(memory+offset,&size,2);
    struct segoff_s edd={.offset=offset,.seg=0x1000};
    assert(fill_generic_edd(edd,&drive,dpte,iface,0x01020304,1)==!success);
    if(!success) {
        for(unsigned i=offset+2;i<65536;i++) assert(memory[i]==0xa5);
        return;
    }
    struct int13dpt_s p;
    memset(&p,0,sizeof(p));
    memcpy(&p,memory+offset,used);
    assert(p.size==(used>=30?30:26));
    assert(p.sector_count==drive.sectors && p.blksize==512);
    assert(p.cylinders==64 && p.heads==16 && p.spt==63);
    if(used>=30) assert(p.dpte.segoff==(dpte?dpte:0xffffffff));
    if(used>=66) {
        assert(p.key==0xbedd && p.dpi_length==used-30);
        assert(checksum_far(0x1000,(void*)(uintptr_t)(offset+30),used-30)==0);
        assert(p.iface_path==(used==74?0x01020304:0x00020304));
    }
    for(unsigned i=offset+used;i<65536;i++) assert(memory[i]==0xa5);
}
int main(void) {
    for(unsigned size=24;size<=80;size++) {
        for(unsigned have_dpte=0;have_dpte<2;have_dpte++) {
            for(unsigned have_iface=0;have_iface<2;have_iface++) {
                unsigned dpte=have_dpte?0x12345678:0;
                unsigned iface=have_iface?(EDD_PCI|EDD_ATA):0;
                unsigned used=size>=30?30:26;
                if(have_iface && size>=66) used=size>=74?74:66;
                test(size,0x800,dpte,iface,used,size>=26);
                test(size,65536-used,dpte,iface,used,size>=26);
                test(size,65536-used+1,dpte,iface,used,0);
            }
        }
    }
    test(30,65535,0,0,0,0);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="lilo-edd-") as td:
    path = Path(td)
    c, exe = path/"probe.c", path/"probe"
    c.write_text(stub + table + source[start:end] + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-int-to-pointer-cast", "-Wno-unused-variable",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("LILO-style EDD records: 685 size/interface/boundary combinations passed")
