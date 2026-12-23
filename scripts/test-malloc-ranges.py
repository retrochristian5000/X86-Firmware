#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run the actual firmware allocator setup against high-memory boundaries."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/malloc.c").read_text()
setup = src[src.index("void\nmalloc_preinit("):
            src.index("// Legacy calls cannot describe arbitrary holes")]
config = (root / "src/config.h").read_text()
defines = "\n".join(line for line in config.splitlines()
                    if line.startswith(("#define BUILD_MIN_HIGHTABLE",
                                        "#define BUILD_MAX_HIGHTABLE",
                                        "#define BUILD_STACK_ADDR",
                                        "#define BUILD_EBDA_MINIMUM",
                                        "#define BUILD_LOWRAM_END",
                                        "#define BUILD_BIOS_ADDR",
                                        "#define BUILD_BIOS_SIZE")))
program = r"""
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
typedef uint32_t u32;
typedef uint8_t u8;
typedef uint64_t u64;
#define ASSERT32FLAT() ((void)0)
#define dprintf(...) ((void)0)
#define ALIGN_DOWN(x,a) ((x) & ~((a)-1))
#define MALLOC_MIN_ALIGN 16
#define E820_RAM 1
#define E820_RESERVED 2
""" + defines + r"""
struct e820entry { u64 start, size; u32 type; };
static struct e820entry e820_list[1];
static int e820_count=1;
struct zone_s { int which; };
static struct zone_s ZoneTmpHigh={1}, ZoneHigh={2}, ZoneTmpLow={3};
static unsigned ranges, reserved;
static bool fail_high;
static u32 temp_start,temp_end,high_start,high_end,low_start,low_end;
static u64 input_start, input_end;
static int alloc_add(struct zone_s *zone, u32 start, u32 end)
{
    if (start==end) return 0; /* An empty interval is never allocatable. */
    assert(start<end);
    if (zone==&ZoneTmpLow) { low_start=start; low_end=end; return 1; }
    assert(start>=input_start && end<=input_end);
    if (zone==&ZoneTmpHigh) {
        ranges++;
        temp_start=start; temp_end=end;
    } else {
        assert(zone==&ZoneHigh);
        if (fail_high) return 0;
        high_start=start; high_end=end;
    }
    return 1;
}
static void e820_remove(u64 start,u64 size) { (void)start; (void)size; }
static void e820_add(u64 start,u64 size,u32 type)
{
    assert(type==E820_RESERVED);
    if (start==BUILD_BIOS_ADDR) return;
    assert(start==high_start && start+size==high_end);
    reserved++;
}
""" + setup + r"""
static void check(u64 start, u64 length, int is_ram)
{
    e820_list[0]=(struct e820entry){start,length,is_ram?E820_RAM:E820_RESERVED};
    input_start=start; input_end=start+length;
    ranges=reserved=temp_start=temp_end=high_start=high_end=0;
    malloc_preinit();
    u64 end=input_end<UINT32_MAX?input_end:UINT32_MAX;
    if (!is_ram || start>=end || end<=0x100000) {
        assert(!ranges && !reserved);
        return;
    }
    /* Independently calculate an available aligned suffix using wide math. */
    u64 usable=end-start, permanent=0, base=end;
    if (usable>=2ULL*BUILD_MAX_HIGHTABLE) {
        u64 trial=(end-BUILD_MAX_HIGHTABLE)/MALLOC_MIN_ALIGN*MALLOC_MIN_ALIGN;
        if (trial-start>=BUILD_MAX_HIGHTABLE) {
            permanent=BUILD_MAX_HIGHTABLE; base=trial;
        }
    }
    if (!permanent && usable>=BUILD_MIN_HIGHTABLE) {
        u64 trial=(end-BUILD_MIN_HIGHTABLE)/MALLOC_MIN_ALIGN*MALLOC_MIN_ALIGN;
        if (trial>=start) {
            permanent=BUILD_MIN_HIGHTABLE; base=trial;
        }
    }
    assert(reserved==(permanent!=0));
    if (permanent) {
        assert(high_start==base && high_end==base+permanent);
    }
    assert(ranges==(base>start));
    if (ranges) assert(temp_start==start && temp_end==base);
}
int main(void)
{
    /* Previously s + 16 MiB wrapped and admitted a non-RAM reservation. */
    check(0xff800000ULL,0x100000,1);
    check(0xff000000ULL,0x1000000,1); /* exact 4 GiB end */
    check(0xfff00000ULL,0x200000,1); /* crossing the 4 GiB boundary */
    const u64 starts[]={0x100000,0x100001,0x1000000,0xfe000000,
                        0xff000000,0xff800000,0xffff0000,0x100000000ULL};
    const u64 sizes[]={1,15,16,BUILD_MIN_HIGHTABLE-1,BUILD_MIN_HIGHTABLE,
                       BUILD_MIN_HIGHTABLE+16,BUILD_MAX_HIGHTABLE-1,
                       BUILD_MAX_HIGHTABLE,2*BUILD_MAX_HIGHTABLE-1,
                       2*BUILD_MAX_HIGHTABLE,2*BUILD_MAX_HIGHTABLE+32,
                       0x100000000ULL};
    unsigned cases=3;
    for(unsigned i=0;i<sizeof(starts)/sizeof(*starts);i++)
    for(unsigned j=0;j<sizeof(sizes)/sizeof(*sizes);j++)
    for(unsigned r=0;r<2;r++) {
        check(starts[i],sizes[j],r); cases++;
    }
    /* CSM ranges have independent bounds. A wrapped high or low
       interval cannot be passed to the allocator as usable storage. */
    input_start=0xffe00000ULL; input_end=0xfff00000ULL;
    ranges=high_start=high_end=low_start=low_end=0;
    malloc_csm_preinit(0xffff0000U,0x20000,0xffe00000U,0x100000);
    assert(!low_start && !low_end && ranges==1);
    assert(high_start==0xffec0000U && high_end==0xfff00000U);
    ranges=high_start=high_end=low_start=low_end=0;
    malloc_csm_preinit(0x60000,0x10000,0xffff0000U,0x20000);
    assert(!ranges && !high_start && !high_end);
    assert(low_start==0x60000 && low_end==0x70000);
    cases+=2;
    /* Metadata failure must not hide an otherwise usable RAM suffix. */
    fail_high=true;
    input_start=0x100000; input_end=0x4100000;
    e820_list[0]=(struct e820entry){input_start,input_end-input_start,E820_RAM};
    reserved=high_start=high_end=0;
    malloc_preinit();
    assert(!reserved && !high_start && !high_end);
    cases++;
    printf("%u firmware RAM-map and CSM allocation boundary cases passed\n",cases);
}
"""
with tempfile.TemporaryDirectory() as temp:
    source=Path(temp)/"test.c"
    binary=Path(temp)/"test"
    source.write_text(program)
    subprocess.run(["cc","-std=gnu11",str(source),"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)

# Exercise the real low-level list allocation and PMM free-space query.
# Zero is a failure sentinel: it may not insert a stack-backed record.
list_header = (root / "src/list.h").read_text().replace(
    '#include "types.h" // container_of', '')
structs = src[src.index("struct allocinfo_s {"):
              src.index("// The various memory zones.")]
reserve = src[src.index("static u32\nalloc_new("):
              src.index("// Reserve space for a 'struct allocdetail_s'")]
add = src[src.index("static int\nalloc_add("):
          src.index("// Release space allocated with alloc_new()")]
getspace = src[src.index("u32\nmalloc_getspace("):
               src.index("// Set a handle associated with an allocation.")]
zone_test = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
typedef uint32_t u32;
typedef uint8_t u8;
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-offsetof(type,member)))
#define ALIGN_DOWN(x,a) ((x)&~((a)-1))
#define ALIGN(x,a) ALIGN_DOWN((x)+(a)-1,a)
#define MALLOC_MIN_ALIGN 16
#define MALLOC_DEFAULT_HANDLE 0xffffffff
""" + list_header + structs + r"""
struct zone_s { struct hlist_head head; };
static struct zone_s ZoneTmpHigh, ZoneTmpLow;
static unsigned details;
static struct allocdetail_s *alloc_new_detail(struct allocdetail_s *temp)
{ (void)temp; details++; return NULL; }
""" + reserve + add + getspace + r"""
int main(void)
{
    struct zone_s zone={0};
    assert(!alloc_add(&zone,100,100));
    assert(!alloc_add(&zone,200,100));
    assert(!details && !zone.head.first);
    assert(!alloc_add(&zone,100,200));
    assert(details==1 && !zone.head.first);

    struct allocinfo_s info={.range_end=16};
    struct allocinfo_s fill={0};
    hlist_add_head(&info.node,&zone.head);
    assert(!alloc_new(&zone,16,16,&fill));
    assert(zone.head.first==&info.node && info.range_end==16);
    assert(!info.node.next);

    info.range_start=64; info.range_end=16;
    assert(!malloc_getspace(&zone));
    info.range_start=0; info.alloc_size=32;
    assert(!malloc_getspace(&zone));
    info.range_start=16; info.range_end=128; info.alloc_size=32;
    assert(malloc_getspace(&zone)==80);
    assert(alloc_new(&zone,32,16,&fill)==96);
    assert(malloc_getspace(&zone)==48);
    puts("7 allocator list and free-space edge cases passed");
}
"""
with tempfile.TemporaryDirectory() as temp:
    source=Path(temp)/"test.c"
    binary=Path(temp)/"test"
    source.write_text(zone_test)
    subprocess.run(["cc","-std=gnu11",str(source),"-o",str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
