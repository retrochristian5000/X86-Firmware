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
         "HOST_CTL_IRQ_EN", "HOST_CTL_AHCI_EN")
defines = [re.search(r"^#define\s+" + name + r"\s+[^\n]+", header, re.M).group(0)
           for name in names]
defines.extend(re.findall(r"^#define AHCI_(?:HOST_)?RESET_TIMEOUT[^\n]+", source, re.M))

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
    if(reg==HOST_CAP) return cap;
    assert(reg==HOST_PORTS_IMPL);
    return (1u<<0)|(1u<<5)|(1u<<31);
}
static void ahci_ctrl_writel(struct ahci_ctrl_s *c, u32 reg, u32 value)
{
    (void)c; assert(reg==HOST_CTL && !unavailable);
    assert(!(value & HOST_CTL_IRQ_EN));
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
    clear_ae=1;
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
    puts("AHCI mode enable, 1-second reset, dead HBA and FCH port mask: 8 cases passed");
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
