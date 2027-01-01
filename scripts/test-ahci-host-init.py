#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the real SeaBIOS AHCI host setup against FCH-style registers."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/hw/ahci.c").read_text()
header = (root / "src/hw/ahci.h").read_text()
start = source.index("static void\nahci_controller_setup(")
if "static int\nahci_wait_host_reset(" in source:
    start = source.index("static int\nahci_wait_host_reset(")
end = source.index("// Locate and init ahci controllers.", start)
names = ("HOST_CAP", "HOST_CTL", "HOST_PORTS_IMPL", "HOST_CTL_RESET",
         "HOST_CTL_IRQ_EN", "HOST_CTL_AHCI_EN", "HOST_VERSION",
         "HOST_CAP2", "HOST_BOHC", "HOST_CAP2_BOH", "HOST_BOHC_BOS",
         "HOST_BOHC_OOS", "HOST_BOHC_SOOE", "HOST_BOHC_OOC", "HOST_BOHC_BB")
defines = [re.search(r"^#define\s+" + name + r"\s+[^\n]+", header, re.M).group(0)
           for name in names]
defines.extend(re.findall(r"^#define AHCI_(?:(?:HOST_)?RESET_TIMEOUT|HANDOFF_TIMEOUT|HANDOFF_BUSY)[^\n]+", source, re.M))

harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint32_t u32;
typedef uint8_t u8;
#define PCI_BASE_ADDRESS_5 0x24
#define PCI_INTERRUPT_LINE 0x3c
#define dprintf(...) ((void)0)
struct pci_device {int bdf;};
struct ahci_ctrl_s {
    struct pci_device *pci_tmp; u8 irq; void *iobase; u32 caps, ports;
};
struct ahci_port_s {int unused;};
static struct ahci_port_s port;
static struct ahci_ctrl_s ctrl;
static u32 ghc, now, reset_done, reset_delay, mask, cap;
static unsigned attempts, enable_after, resets, busmasters, writes, timeouts;
static int unavailable, stuck, clear_ae, fail_after_reset;
static u32 version, cap2, bohc, release_at, busy_at;
static unsigned bohc_writes, cap2_reads, bohc_reads;
static int reject_oos;
static int create_bounce_buf(void) {return 0;}
static void *pci_enable_membar(struct pci_device *p, u32 reg)
{ (void)p; assert(reg==PCI_BASE_ADDRESS_5); return &ctrl; }
static void *malloc_fseg(unsigned n) { assert(n==sizeof ctrl); return &ctrl; }
#define free(p) ((void)(p))
static void warn_noalloc(void) { assert(0); }
static void warn_timeout(void) { timeouts++; }
static u8 pci_config_readb(int bdf, u32 reg)
{ assert(bdf==1 && reg==PCI_INTERRUPT_LINE); return 11; }
static void pci_enable_busmaster(struct pci_device *p)
{ (void)p; assert(resets==1 && (ghc & HOST_CTL_AHCI_EN) &&
                  !(ghc & (HOST_CTL_RESET | HOST_CTL_IRQ_EN))); busmasters++; }
static u32 timer_calc(u32 ms) {return now+ms;}
static int timer_check(u32 end) {return now>=end;}
static void yield(void) { ++now; assert(now<4000); }
static void mdelay(u32 ms) {now+=ms; assert(now<4000);}
static u32 ahci_ctrl_readl(struct ahci_ctrl_s *c, u32 reg)
{
    (void)c;
    if (unavailable) return UINT32_MAX;
    if (reg==HOST_CTL) {
        if ((ghc & HOST_CTL_RESET) && !stuck && now>=reset_done) {
            ghc &= ~(HOST_CTL_RESET|HOST_CTL_IRQ_EN);
            if(clear_ae) ghc &= ~HOST_CTL_AHCI_EN;
        }
        return ghc;
    }
    assert(ghc & HOST_CTL_AHCI_EN);
    if(reg==HOST_VERSION) return version;
    if(reg==HOST_CAP2) { cap2_reads++; return cap2; }
    if(reg==HOST_BOHC) {
        bohc_reads++;
        assert(cap2 & HOST_CAP2_BOH);
        if ((bohc & HOST_BOHC_OOS) && busy_at && now >= busy_at)
            bohc |= HOST_BOHC_BB;
        if ((bohc & HOST_BOHC_OOS) && release_at && now >= release_at)
            bohc &= ~(HOST_BOHC_BOS|HOST_BOHC_BB);
        return bohc;
    }
    if(reg==HOST_CAP) return cap;
    assert(reg==HOST_PORTS_IMPL);
    return (1u<<0)|(1u<<5)|(1u<<31);
}
static void ahci_ctrl_writel(struct ahci_ctrl_s *c, u32 reg, u32 value)
{
    (void)c; assert(!unavailable);
    if(reg==HOST_BOHC) {
        bohc_writes++;
        assert(!resets);
        if(bohc & (HOST_BOHC_BOS | HOST_BOHC_BB)) {
            assert(value & HOST_BOHC_SOOE);
            assert(!(value & HOST_BOHC_OOC));
        }
        bohc=(bohc & (HOST_BOHC_BOS|HOST_BOHC_BB|HOST_BOHC_OOC))
             | (value & (HOST_BOHC_OOS|HOST_BOHC_SOOE));
        if(value & HOST_BOHC_OOC) bohc &= ~HOST_BOHC_OOC;
        if(reject_oos) bohc &= ~HOST_BOHC_OOS;
        return;
    }
    assert(reg==HOST_CTL);
    if(value & HOST_CTL_RESET) {
        assert(!(value & HOST_CTL_IRQ_EN));
        assert(!(bohc & (HOST_BOHC_BOS | HOST_BOHC_BB | HOST_BOHC_SOOE)));
    }
    writes++;
    if(value&HOST_CTL_RESET) {
        /* FCH-like controller rejects HR while AE is disabled. */
        assert(ghc & HOST_CTL_AHCI_EN);
        assert(!(ghc & HOST_CTL_RESET));
        resets++; ghc|=HOST_CTL_RESET;
        reset_done=now+reset_delay;
    } else {
        attempts++;
        if(attempts>=enable_after && !(resets&&fail_after_reset))
            ghc=value;
    }
}
static struct ahci_port_s *ahci_port_alloc(struct ahci_ctrl_s *c,u32 pnr)
{(void)c; mask|=1u<<pnr; return &port;}
static void ahci_port_detect(void *p) {(void)p;}
static void run_thread(void (*f)(void*),void*p) {f(p);}
'''
checks = r'''
static void prepare(u32 initial)
{
    ghc=initial; now=reset_done=mask=0; attempts=resets=busmasters=writes=timeouts=0;
    reset_delay=800; enable_after=1; cap=31; unavailable=stuck=fail_after_reset=0;
    clear_ae=1; version=0x00010301; cap2=bohc=release_at=busy_at=0;
    bohc_writes=cap2_reads=bohc_reads=reject_oos=0;
}
int main(void)
{
    struct pci_device p={1};
    prepare(HOST_CTL_IRQ_EN);
    enable_after=3;
    ahci_controller_setup(&p);
    assert(resets==1 && busmasters==1 && attempts>=4 && now>=800);
    assert(mask==((1u<<0)|(1u<<5)|(1u<<31)));
    prepare(HOST_CTL_AHCI_EN); clear_ae=0; reset_delay=0;
    ahci_controller_setup(&p); assert(resets==1&&busmasters==1);
    prepare(0); enable_after=99;
    ahci_controller_setup(&p); assert(!resets&&!busmasters&&!mask&&attempts<=5);
    prepare(0); stuck=1;
    ahci_controller_setup(&p); assert(resets==1&&!busmasters&&!mask&&now<=1100);
    prepare(0); fail_after_reset=1;
    ahci_controller_setup(&p); assert(resets==1&&!busmasters&&!mask);
    prepare(0); unavailable=1;
    ahci_controller_setup(&p); assert(!writes&&!resets&&!busmasters&&!mask);
    prepare(HOST_CTL_RESET); reset_done=10; reset_delay=700;
    ahci_controller_setup(&p); assert(resets==1&&busmasters==1&&now>=710);
    prepare(0); cap=UINT32_MAX;
    ahci_controller_setup(&p); assert(!busmasters&&!mask);
    prepare(0); version=0x00010100;
    ahci_controller_setup(&p); assert(busmasters==1 && !cap2_reads && !bohc_reads);
    prepare(0); cap2=HOST_CAP2_BOH;
    ahci_controller_setup(&p); assert(busmasters==1 && bohc_writes==2);
    prepare(HOST_CTL_IRQ_EN); cap2=HOST_CAP2_BOH;
    bohc=HOST_BOHC_BOS|HOST_BOHC_SOOE|HOST_BOHC_OOC;
    release_at=15;
    ahci_controller_setup(&p); assert(busmasters==1 && now>=815 && bohc==HOST_BOHC_OOS);
    prepare(0); cap2=HOST_CAP2_BOH;
    bohc=HOST_BOHC_BOS|HOST_BOHC_SOOE; busy_at=15; release_at=1800;
    ahci_controller_setup(&p); assert(busmasters==1 && now>=2600);
    prepare(0); cap2=HOST_CAP2_BOH; bohc=HOST_BOHC_BOS|HOST_BOHC_SOOE;
    ahci_controller_setup(&p); assert(!resets&&!busmasters&&now==25&&bohc_writes==1);
    prepare(0); cap2=HOST_CAP2_BOH; bohc=HOST_BOHC_BOS|HOST_BOHC_SOOE;
    busy_at=10;
    ahci_controller_setup(&p); assert(!resets&&!busmasters&&now>=2010&&bohc_writes==1);
    prepare(0); cap2=HOST_CAP2_BOH; reject_oos=1;
    ahci_controller_setup(&p); assert(!resets&&!busmasters&&bohc_writes==1);
    prepare(0); cap2=UINT32_MAX;
    ahci_controller_setup(&p); assert(!resets&&!busmasters&&!bohc_writes);
    puts("AHCI mode enable, host reset and BIOS ownership: 16 cases passed");
}
'''
with tempfile.TemporaryDirectory(prefix="seabios-fch-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text("\n".join(defines) + harness + source[start:end] + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra",
                    "-Werror", "-Wno-unused-function", "-fsanitize=undefined",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=10)
