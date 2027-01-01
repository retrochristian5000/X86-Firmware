#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Run real Multiboot input parsing and E820 insertion in freestanding ILP32."""
from pathlib import Path
import errno
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/fw/multiboot.c").read_text()
e820 = (root / "src/e820map.c").read_text()
e820 = "\n".join(line for line in e820.splitlines() if not line.startswith("#include"))
header = r'''
#include "std/multiboot.h"
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef __SIZE_TYPE__ size_t;
#define NULL ((void *)0)
#define CONFIG_MULTIBOOT 1
#define VARFSEG
#define BUILD_MAX_E820 128
#define E820_RAM 1
#define E820_RESERVED 2
#define E820_ACPI 3
#define E820_NVS 4
#define E820_UNUSABLE 5
static void dprintf(int level, const char *fmt, ...) { (void)level; (void)fmt; }
struct e820entry { u64 start, size; u32 type; };
#ifdef __i386__
static void finish(int code) {
    __asm__ volatile("int $0x80" :: "a"(1), "b"(code) : "memory");
    __builtin_unreachable();
}
#define TEST_ENTRY void _start(void)
#else
extern void exit(int);
static void finish(int code) { exit(code); __builtin_unreachable(); }
#define TEST_ENTRY int main(void)
#endif
#define panic(...) finish(99)
static void *memmove(void *d, const void *s, size_t n) {
    u8 *out=d; const u8 *in=s;
    if(out<in) {for(size_t i=0;i<n;i++) out[i]=in[i];}
    else {while(n) {n--; out[n]=in[n];}}
    return d;
}
static void *memcpy(void *d, const void *s, size_t n) {
    return memmove(d,s,n);
}
static int memcmp(const void *a,const void *b,size_t n) {
    const u8 *x=a,*y=b;for(size_t i=0;i<n;i++) if(x[i]!=y[i]) return 1;
    return 0;
}
static u32 entry_elf_eax, entry_elf_ebx;
'''
parser = source[source.index("static int\nmultiboot_range32"):
                source.index("// EFI GRUB may leave")]
parser += source[source.index("static u32\nmultiboot_e820_type"):
                 source.index("// Copy a file to memory")]
module_stubs = r'''
struct romfile_s {struct romfile_s *next;char name[128];u32 size;
    int (*copy)(struct romfile_s *, void *, u32);};
struct mbfs_romfile_s {struct romfile_s file;void *data;};
#define container_of(ptr, type, member) ((type *)((char *)(ptr)-__builtin_offsetof(type,member)))
static void *memset(void *p,int c,size_t n) {u8 *d=p;for(size_t i=0;i<n;i++) d[i]=c;return p;}
static void iomemcpy(void *d,const void *s,size_t n) {memcpy(d,s,n);}
static char arena[1024] __attribute__((aligned(16)));
static u32 arena_used, added, vga_calls;
static struct romfile_s *loaded;
static void *malloc_tmp(size_t n) {
    if(n>sizeof(arena)-arena_used) return NULL;
    void *r=arena+arena_used; arena_used+=(n+15)&~15;return r;
}
static void free(void *p) {(void)p;}
static void warn_noalloc(void) {}
static void romfile_add(struct romfile_s *p) {loaded=p;added++;}
static void multiboot_prepare_vga(struct multiboot_info *p) {(void)p;vga_calls++;}
'''
module_code = source[source.index("static int\nmbfs_copyfile"):
                     source.index("// SeaVGABIOS")]
module_code += source[source.index("void\nmultiboot_init(void)"):
                      source.index("// Only a real Multiboot launch")]
tests = r'''
static struct multiboot_info mbi;
static struct multiboot_mmap_entry map[3];
static struct multiboot_mod_list mods[2];
static char mod_name[] = "module name=vgaroms/vgabios.bin";
static char payload[32], unterminated[MULTIBOOT_STRING_LIMIT];
static int type_at(u64 a) {
    for(int i=0;i<e820_count;i++)
        if(a>=e820_list[i].start && a-e820_list[i].start<e820_list[i].size)
            return e820_list[i].type;
    return 0;
}
#define CHECK(condition, code) do { if (!(condition)) finish(code); } while (0)
TEST_ENTRY {
    entry_elf_eax=MULTIBOOT_BOOTLOADER_MAGIC;
    entry_elf_ebx=(u32)&mbi;
    mbi.flags=MULTIBOOT_INFO_MEM_MAP;
    mbi.mmap_addr=(u32)map; mbi.mmap_length=sizeof(map);
    // Reservation appears before an overlapping RAM entry, plus a real gap.
    map[0]=(struct multiboot_mmap_entry){20,0x10000,0x10000,2};
    map[1]=(struct multiboot_mmap_entry){20,0,0x100000,1};
    map[2]=(struct multiboot_mmap_entry){20,0x200000,0x200000,1};
    e820_add(0,16*1024*1024,E820_RAM);
    CHECK(multiboot_import_map(&mbi),1);
    CHECK(type_at(0x1000)==E820_RAM,2);
    CHECK(type_at(0x10000)==E820_RESERVED,3);
    CHECK(type_at(0x180000)==0,4);
    CHECK(type_at(0x300000)==E820_RAM,5);
    CHECK(type_at(0x800000)==0,6);
    // Malformed map cannot partially replace the existing entries.
    int saved=e820_count;
    map[2].size=0xffffffff;
    CHECK(!multiboot_import_map(&mbi) && e820_count==saved,7);
    map[2].size=20; map[2].addr=~(u64)0-1; map[2].len=8;
    CHECK(!multiboot_import_map(&mbi) && e820_count==saved,8);
    map[0].len=map[1].len=map[2].len=0;
    CHECK(!multiboot_import_map(&mbi) && e820_count==saved,31);
    // A handoff without a map must still reserve metadata and module bytes.
    mbi.flags=MULTIBOOT_INFO_MODS;
    mbi.mods_addr=(u32)mods; mbi.mods_count=1;
    mods[0]=(struct multiboot_mod_list){(u32)payload,(u32)payload+sizeof(payload),(u32)mod_name,0};
    multiboot_preinit();
    CHECK(type_at((u32)&mbi)==E820_RESERVED,9);
    CHECK(type_at((u32)mods)==E820_RESERVED,10);
    CHECK(type_at((u32)payload)==E820_RESERVED,11);
    CHECK(type_at((u32)mod_name)==E820_RESERVED,12);
    mbi.mods_addr=0xfffffff0; mbi.mods_count=2;
    CHECK(!multiboot_modules(&mbi),13);
    mbi.mods_addr=(u32)mods; mbi.mods_count=0xffffffff;
    CHECK(!multiboot_modules(&mbi),14);
    mbi.mods_count=0; CHECK(!multiboot_modules(&mbi),15);
    CHECK(!multiboot_range32(0xffffffff,2),16);
    CHECK(multiboot_range32(0xffffffff,1),17);
    // Exact-fit, overflow, empty names and token boundaries.
    char dest[5]={'?','?','?','?','!'};
    CHECK(extract_filename(dest,"name=abc",9,4),18);
    CHECK(!memcmp(dest,"abc",4) && dest[4]=='!',19);
    CHECK(!extract_filename(dest,"name=abcd",10,4) && dest[4]=='!',20);
    CHECK(!extract_filename(dest,"name=",6,4),21);
    CHECK(!extract_filename(dest,"xname=abc",10,4),22);
    CHECK(extract_filename(dest,"x\tname=ab\tfoo",14,4) && !memcmp(dest,"ab",3),23);
    CHECK(!extract_filename(dest,"na",3,4),24);
    CHECK(multiboot_string_length((u32)mod_name)==sizeof(mod_name),25);
    for(u32 i=0;i<sizeof(unterminated);i++) unterminated[i]='x';
    CHECK(!multiboot_string_length((u32)unterminated),26);
    // Run the real module loader: backwards ranges and bad names must not
    // become huge allocations, while valid ROM modules still reach romfile.
    mbi.mods_addr=(u32)mods; mbi.mods_count=2;
    mods[1]=(struct multiboot_mod_list){(u32)payload+16,(u32)payload,(u32)mod_name,0};
    payload[0]='X';
    multiboot_init();
    CHECK(added==1 && vga_calls==1,27);
    CHECK(loaded && loaded->size==sizeof(payload),28);
    char result[32];
    CHECK(loaded->copy(loaded,result,sizeof(result))==sizeof(payload) && result[0]=='X',29);
    mbi.mods_addr=0xfffffff0; mbi.mods_count=2;
    multiboot_init();
    CHECK(added==1 && vga_calls==2,30);
    finish(0);
}
'''
with tempfile.TemporaryDirectory() as work:
    file = Path(work) / "test.c"
    binary = Path(work) / "test"
    file.write_text(header + e820 + "\n" + parser + module_stubs + module_code + tests)
    subprocess.run(["gcc", "-m32", "-std=gnu11", "-ffreestanding", "-fno-builtin",
                    "-fno-pie", "-no-pie", "-nostdlib", "-static", "-fno-stack-protector",
                    "-Wall", "-Wextra", "-Werror", "-Wno-unused-function",
                    "-I" + str(root / "src"), str(file), "-o", str(binary)], check=True)
    try:
        subprocess.run([str(binary)], check=True)
        print("31 Multiboot ILP32 map, reservation, pointer, and name checks passed")
    except OSError as error:
        if error.errno != errno.ENOEXEC:
            raise
        # Some restricted Linux executors disable IA32 execution. Keep the
        # successful ILP32 build and run the same code with low, non-PIE
        # static addresses on the native x86-64 host.
        subprocess.run(["gcc", "-m64", "-std=gnu11", "-fno-builtin", "-fno-pie",
                        "-no-pie", "-Wno-pointer-to-int-cast", "-Wno-int-to-pointer-cast",
                        "-I" + str(root / "src"), str(file), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
        print("ILP32 compiled; 31 native low-address parser checks passed")
