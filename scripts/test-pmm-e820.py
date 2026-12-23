#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the actual PMM allocation/deallocation dispatch and E820 ownership."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
malloc = (root / "src/malloc.c").read_text()
pmm = (root / "src/pmm.c").read_text()
legacy = (root / "src/legacy-memory.h").read_text()
legacy = legacy[legacy.index("#define LEGACY_ONE_MIB"):
                legacy.index("static inline u16\nlegacy_88_kib(")]
e820 = (root / "src/e820map.c").read_text()
e820 = e820[e820.index("struct e820entry e820_list"):
            e820.index("// Remove any definitions in a memory range")]
e820 = e820.replace("void\ne820_add(", "static void\nreal_e820_add(")
structs = malloc[malloc.index("struct allocinfo_s {"):
                 malloc.index("// The various memory zones.")]
free = malloc[malloc.index("int\nmalloc_pfree("):
              malloc.index("\nvoid\nfree(")]
reservation = ""
if "u32\nmalloc_palloc_reserved(" in malloc:
    start = malloc.index("u32\nmalloc_palloc_reserved(")
    reservation = malloc[start:malloc.index("// Allocate virtual memory", start)]
dispatch = pmm[pmm.index("static u32\nhandle_pmm00("):
               pmm.index("// PMM - find")]
release = pmm[pmm.index("static u32\nhandle_pmm02("):
              pmm.index("static u32\nhandle_pmmXX(")]
program = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <string.h>
#include <stdio.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define ASSERT32FLAT() ((void)0)
#define container_of(ptr,type,field) ((type *)((char *)(ptr)-offsetof(type,field)))
#define dprintf(...) ((void)0)
#define MALLOC_MIN_ALIGN 16
#define MALLOC_DEFAULT_HANDLE 0xffffffffu
#define E820_RAM 1
#define E820_RESERVED 2
#define CONFIG_CSM 0
#define E820_ACPI 3
#define E820_NVS 4
#define E820_UNUSABLE 5
#define BUILD_MAX_E820 8
#define VARFSEG
#define panic(...) assert(0)
struct hlist_node {void *next, **pprev;};
""" + structs + r"""
struct zone_s {int which;};
static struct zone_s ZoneTmpHigh={1}, ZoneHigh={2}, ZoneLow={3}, ZoneTmpLow={4};
static struct allocdetail_s detail;
static const u32 address=0x2000000, length=0x400000;
static int map_type, allocations, allocated, frees, reserves, returns;
static bool fail, ordinary, originally_ram;
static u32 pmm_paragraph_bytes(u32 p) {return p<=0x7fffffff/16?p*16:0;}
static int __ffs(u32 p) {return __builtin_ctz(p);}
static u32 malloc_getspace(struct zone_s *z){(void)z;return 0;}
static u32 malloc_palloc(struct zone_s *z,u32 size,u32 align)
{
    (void)align; assert(size==length);
    if (fail || ((z==&ZoneHigh || z==&ZoneLow) && !ordinary)) return 0;
    assert(!allocated); allocated=1; allocations++;
    memset(&detail,0,sizeof(detail));
    detail.datainfo.range_start=address;
    detail.datainfo.alloc_size=size;
    return address;
}
static struct allocinfo_s *alloc_find(u32 data)
{ return allocated && data==address ? &detail.datainfo : NULL; }
static u32 virt_to_phys(void *ptr) { (void)ptr; return 0; }
static void alloc_free(struct allocinfo_s *info)
{
    assert(info==&detail.datainfo || info==&detail.detailinfo);
    if (info==&detail.datainfo) { assert(allocated); allocated=0; }
    frees++;
}
static void malloc_sethandle(u32 data,u32 handle)
{ assert(data==address);detail.handle=handle; }
struct e820entry {u64 start,size;u32 type;};
""" + legacy + e820 + r"""
static void e820_add(u64 data,u64 size,u32 type)
{
    assert(data==address && size==length);
    if(type==E820_RESERVED){reserves++;map_type=E820_RESERVED;}
    else{assert(type==E820_RAM && map_type==E820_RESERVED && originally_ram);
         returns++;map_type=E820_RAM;}
    real_e820_add(data,size,type);
}
""" + reservation + free + dispatch + release + r"""
int main(void)
{
    /* PMM function 0: request permanent high memory with no spare ZoneHigh. */
    u16 args[]={0,length/16 & 0xffff,length/16>>16,0xffff,0xffff,10};
    u16 dealloc[]={2,address&0xffff,address>>16};
    for(unsigned flags=10;flags<=11;flags++)
    for(unsigned mode=0;mode<4;mode++){
        args[5]=flags;
        allocated=allocations=frees=reserves=returns=0;
        fail=mode==1;ordinary=mode==2;originally_ram=mode!=3;
        map_type=originally_ram?E820_RAM:E820_RESERVED;
        e820_count=1;
        e820_list[0]=(struct e820entry){0x100000,0x3f00000,map_type};
        assert(handle_pmm00(args)==(fail?0:address));
        if(fail){assert(!allocated&&!reserves&&!returns);continue;}
        assert(allocated && allocations==1);
        assert(reserves==!ordinary);
        if(!ordinary && originally_ram) {
            assert(e820_count==3);
            assert(legacy_contiguous_ram(e820_list,e820_count,0x100000)==
                   address-0x100000);
        }
        assert(handle_pmm02(dealloc)==0 && frees==2);
        assert(returns==(!ordinary && originally_ram));
        assert(map_type==(originally_ram?E820_RAM:E820_RESERVED));
        assert(e820_count==1 && e820_list[0].type==map_type);
        assert(e820_list[0].size==0x3f00000 && e820_list[0].start==0x100000);
        assert(handle_pmm02(dealloc)==1); /* no double-free or double giveback */
        assert(frees==2);
    }
    puts("8 real PMM fallback allocation/free ownership scenarios passed");
}
"""
with tempfile.TemporaryDirectory() as temp:
    source=Path(temp)/"test.c"
    binary=Path(temp)/"test"
    source.write_text(program)
    subprocess.run(["cc","-std=gnu11",str(source),"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
