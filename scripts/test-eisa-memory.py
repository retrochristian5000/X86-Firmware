#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test actual EISA BIOS slot and function handlers against E820 fixtures."""
from pathlib import Path
import subprocess
import tempfile
import os

root = Path(__file__).resolve().parents[1]
source = (root / "src/system.c").read_text()
start = source.index("static int\neisa_memory_function(")
end = source.index("static void\nhandle_15e801(", start)
post = (root / "src/post.c").read_text()
pstart = post.index("    if (CONFIG_QEMU) {", post.index("// Existing QEMU Dell EISA"))
pend = post.index("\n    HaveRunPost = 2;", pstart)
setup = "static void setup(void) {\n" + post[pstart:pend] + "\n}\n"
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define E820_RAM 1
#define LEGACY_4_GIB 0x100000000ull
#define RET_EUNSUPPORTED 0x86
#define GET_GLOBAL(x) (x)
#define R16(w,h,l) union {u16 w; struct {u8 l,h;};}
struct bregs {R16(ax,ah,al); R16(bx,bh,bl); R16(cx,ch,cl);
              R16(dx,dh,dl); u16 ds,si,di; int cf;};
static u32 EisaBoardId;
static char BiosEisaSignature[4];
#define CONFIG_QEMU 1
static u64 model_file;
static u32 slot_id;
static unsigned port_reads;
static u64 romfile_loadint(const char *name,u64 fallback){
    assert(!strcmp(name,"opt/org.seabios/whp-dell-model") && !fallback);
    return model_file;
}
static u32 inl(u16 port){assert(port==0xc80);port_reads++;return slot_id;}
struct entry {u64 start,size; u32 type;};
static struct entry e820_list[8];
static int e820_count;
static u8 guest[65536];
static int legacy_buffer_fits(u16 off,u32 len){return len<=65536u-off;}
static void set_code_invalid_silent(struct bregs *r,u8 code){r->cf=1;r->ah=code;}
static void set_code_success(struct bregs *r){r->cf=0;r->ah=0;}
static void memset_far(u16 seg,void *ptr,u8 c,u32 n){
    assert(seg==0x1000);memset(guest+(uintptr_t)ptr,c,n);
}
#define SET_FARVAR(seg,var,val) do {assert((seg)==0x1000);guest[(uintptr_t)&(var)]=(u8)(val);} while (0)
"""
checks = r"""
static struct bregs call(u16 ax,u16 cx,u16 si){
    struct bregs r={.ax=ax,.cx=cx,.ds=0x1000,.si=si,.cf=1};
    handle_15d8(&r);return r;
}
int main(void){
    e820_list[0]=(struct entry){0,0xa0000,1};
    e820_list[1]=(struct entry){0x100000,0xe00000,1};
    e820_list[2]=(struct entry){0xf00000,0x100000,2};
    e820_list[3]=(struct entry){0x1000000,0x7000000,1};
    e820_list[4]=(struct entry){0x8000000,0x100000,3};
    e820_list[5]=(struct entry){0x100000000ull,0x4000000,1};
    e820_count=6;
    memset(guest,0xa5,sizeof guest);
    struct bregs r=call(0xd800,0,0x100);
    assert(r.cf && r.ah==0x86);
    model_file=0;slot_id=0x0100ac10;setup();
    assert(!EisaBoardId && !port_reads);
    model_file=1;slot_id=0xffffffff;setup();
    assert(!EisaBoardId && port_reads==1);
    slot_id=0x0100ac10;setup();
    assert(EisaBoardId==slot_id && !memcmp(BiosEisaSignature,"EISA",4));
    r=call(0xd800,0,0x100);
    assert(!r.cf && r.ax==0x10 && r.dh==4 && r.dl==2);
    assert(r.di==0xac10 && r.si==0x0100 && r.bx==0 && r.cx==0);
    const u32 bases[]={0,0x100000,0x1000000,0x5000000};
    const u32 sizes[]={640,14336,65536,49152};
    for(unsigned i=0;i<4;i++){
        r=call(0xd801,i<<8,0x100);
        assert(!r.cf && r.ah==0 && r.si==0x100);
        u8 *p=guest+0x100;
        assert(p[-1]==0xa5 && p[320]==0xa5);
        assert(p[0]==0x10 && p[1]==0xac && p[2]==0 && p[3]==1);
        assert(p[4]==0x10 && p[0x22]==2);
        assert(p[0x73]==1 && p[0x74]==0x0a);
        assert(((u32)p[0x75]<<8 | (u32)p[0x76]<<16 |
                (u32)p[0x77]<<24)==bases[i]);
        assert(((u32)p[0x78] | (u32)p[0x79]<<8)==(sizes[i]&0xffff));
        for(unsigned j=0x7a;j<320;j++)assert(p[j]==0);
    }
    memset(guest,0xa5,sizeof guest);
    r=call(0xd801,0x400,0x100); assert(r.cf&&r.ah==0x81);
    r=call(0xd801,1,0x100); assert(r.cf&&r.ah==0x83);
    r=call(0xd800,16,0x100); assert(r.cf&&r.ah==0x80);
    r=call(0xd802,0,0x100); assert(r.cf&&r.ah==0x86);
    r=call(0xd881,0,0x100); assert(r.cf&&r.ah==0x86);
    r=call(0xd801,0,0xfec1); assert(r.cf&&r.ah==0x86);
    for(unsigned i=0;i<sizeof guest;i++)assert(guest[i]==0xa5);
    r=call(0xd801,0,0xfec0);assert(!r.cf);
    e820_count=1;e820_list[0]=(struct entry){0xfffff001,0xffffffffffffffffull,1};
    r=call(0xd800,0,0); assert(!r.cf&&r.dh==1);
    r=call(0xd801,0,0x100); assert(!r.cf&&guest[0x178]==3);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-eisa-") as tmp:
    c = Path(tmp)/"test.c"
    exe = Path(tmp)/"test"
    c.write_text(stub + source[start:end] + setup + checks)
    subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall",
                    "-Wextra","-Werror","-Wno-int-to-pointer-cast",
                    str(c),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print("EISA BIOS slot/memory descriptors, holes, 64 MiB chunks and buffer bounds passed")
