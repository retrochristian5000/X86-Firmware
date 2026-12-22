#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the real INT 17h handlers using deterministic ISA port I/O."""
from pathlib import Path
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/serial.c").read_text()
start = source.index("static void\nhandle_1700(")
end = source.index("static void\nhandle_17XX(", start)
program = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
struct bregs { u8 ah, al, cf; u16 dx; };
static u8 lpt_timeout[3] = {20,20,20};
#define GET_BDA(x) (x)
static u16 port;
static u8 control, statuses[4], values[4];
static u16 ports[4];
static unsigned status_pos, status_len, writes, delays, polls, yields;
static unsigned timeout_after;
static int ready_before_strobe;
static u16 getLptAddr(struct bregs *regs) {
    if (!port) regs->cf=1;
    return port;
}
static u8 inb(u16 p) {
    if (p == port+2) return control;
    assert(p == port+1 && status_pos < status_len);
    u8 v=statuses[status_pos++];
    if (!writes && (v&0x80)) ready_before_strobe=1;
    return v;
}
static void outb(u8 v,u16 p) {
    assert(writes<4);
    ports[writes]=p;values[writes++]=v;
    if (p==port+2) {
        if (v&1) assert(ready_before_strobe);
        control=v;
    }
}
static u32 irqtimer_calc_ticks(u8 ticks){assert(ticks==20);return 7;}
static int irqtimer_check(u32 end){assert(end==7);return ++polls>=timeout_after;}
static void yield(void){yields++;}
static void udelay(unsigned usec){assert(usec==5);delays++;}
static void set_success(struct bregs *regs){regs->cf=0;}
""" + source[start:end] + r"""
static void reset(u16 base, u8 initial)
{
    port=base;control=initial;
    status_pos=writes=delays=polls=yields=0;
    ready_before_strobe=0;
    timeout_after=3;
}
static void run(u16 base, u8 initial)
{
    struct bregs r={.al='X',.cf=1};
    reset(base,initial);
    statuses[0]=0xdf; // ready, ACK already inactive, raw reserved bits set
    statuses[1]=0x5f; // device may become busy again after strobe
    status_len=2;
    handle_1700(&r);
    assert(!r.cf&&r.ah==((0x5f^0x48)&0xf8)&&r.al=='X');
    assert(writes==3&&delays==1&&polls==0&&yields==0&&status_pos==2);
    assert(ports[0]==base&&values[0]=='X');
    assert(ports[1]==base+2&&values[1]==(initial|1));
    assert(ports[2]==base+2&&values[2]==(initial&~1));
    reset(base,initial);
    statuses[0]=0x40;statuses[1]=0x40;statuses[2]=0xc0;statuses[3]=0xc0;
    status_len=4;
    handle_1700(&r);
    assert(writes==3&&delays==1&&polls==2&&yields==2&&status_pos==4);
    assert(r.ah==0x88);
    reset(base,initial);
    statuses[0]=statuses[1]=statuses[2]=0x47;status_len=3;
    handle_1700(&r);
    assert(!r.cf&&r.ah==9&&writes==0&&delays==0&&polls==3&&yields==2);
    // Raw IRQ/reserved bits cannot set the BIOS timeout flag.
    reset(base,initial);
    statuses[0]=0xdf;status_len=1;
    handle_1702(&r);
    assert(r.ah==0x90&&!r.cf&&writes==0);
    reset(base,initial);
    statuses[0]=0xdf;status_len=1;
    handle_1701(&r);
    assert(r.ah==0x90&&!r.cf&&writes==2&&delays==1);
}
int main(void) {
    for (unsigned i=0;i<3;i++) {
        u16 base=(u16[]){0x3bc,0x378,0x278}[i];
        run(base,0x0c);
        run(base,0x1e);
    }
    struct bregs r={.al='X'};
    reset(0,0);
    handle_1700(&r);
    assert(r.cf&&writes==0&&status_pos==0);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-isa-printer-") as tmp:
    c = Path(tmp)/"test.c"
    exe = Path(tmp)/"test"
    c.write_text(program)
    subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall",
                    "-Wextra","-Werror",str(c),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print("ISA printer readiness/strobe/timeout/status passed at all three port bases")
