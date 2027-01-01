#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Run actual AHCI port setup/teardown with inherited DMA engine state."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/hw/ahci.c").read_text()
header = (root / "src/hw/ahci.h").read_text()
start = source.index("static int\nahci_port_reset(")
end = source.index("#define MAXMODEL", start)
names = ("PORT_CMD", "PORT_IRQ_MASK", "PORT_IRQ_STAT", "PORT_CMD_START",
         "PORT_CMD_LIST_ON", "PORT_CMD_FIS_RX", "PORT_CMD_FIS_ON",
         "PORT_LST_ADDR", "PORT_LST_ADDR_HI", "PORT_FIS_ADDR",
         "PORT_FIS_ADDR_HI", "HOST_CAP_64", "PORT_SCR_STAT")
defines = [re.search(r"^#define\s+" + name + r"\s+[^\n]+", header, re.M).group(0)
           for name in names]
defines.extend(re.findall(r"^#define AHCI_(?:RESET|LINK)_TIMEOUT[^\n]+", source, re.M))
harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t u32;
struct ahci_ctrl_s {u32 caps;};
struct ahci_port_s {
    struct ahci_ctrl_s *ctrl;
    u32 pnr;
    void *list, *fis, *cmd;
};
#define dprintf(...) ((void)0)
static u32 now, cmd, cr_end, fr_end, link_at, sstatus;
static unsigned address_writes, allocs, frees, irq_mask, irq_ack, timeouts;
static unsigned fail_alloc, writes;
static int cr_stuck, fr_stuck, dead;
static u32 timer_calc(u32 ms) {return now+ms;}
static int timer_check(u32 end) {return now>=end;}
static void yield(void) {assert(++now<1100);}
static void warn_timeout(void) {timeouts++;}
static void warn_noalloc(void) {}
static void *malloc_fseg(unsigned n) {
    if(++allocs==fail_alloc) return NULL;
    return calloc(1,n);
}
static void *memalign_high(unsigned align, unsigned n) {
    if(++allocs==fail_alloc) return NULL;
    void *p=NULL;
    assert(posix_memalign(&p,align,n)==0);
    return p;
}
static void tracked_free(void *p) {if(p) frees++; free(p);}
#define free tracked_free
static u32 ahci_port_readl(struct ahci_ctrl_s *c,u32 p,u32 reg) {
    (void)c; assert(p==5);
    if(dead) return UINT32_MAX;
    if(reg==PORT_IRQ_STAT) return 0x01;
    if(reg==PORT_SCR_STAT) return link_at && now>=link_at ? 0x123 : sstatus;
    assert(reg==PORT_CMD);
    if(!(cmd & PORT_CMD_START) && !cr_stuck && now>=cr_end)
        cmd &= ~PORT_CMD_LIST_ON;
    if(!(cmd & PORT_CMD_FIS_RX) && !fr_stuck && now>=fr_end)
        cmd &= ~PORT_CMD_FIS_ON;
    return cmd;
}
static void ahci_port_writel(struct ahci_ctrl_s *c,u32 p,u32 reg,u32 val) {
    (void)c; assert(p==5 && !dead); writes++;
    if(reg==PORT_CMD) {
        if((cmd & PORT_CMD_FIS_RX) && !(val & PORT_CMD_FIS_RX))
            assert(!(cmd & (PORT_CMD_START|PORT_CMD_LIST_ON)));
        if((cmd & PORT_CMD_START) && !(val & PORT_CMD_START)) cr_end=now+20;
        if((cmd & PORT_CMD_FIS_RX) && !(val & PORT_CMD_FIS_RX)) fr_end=now+25;
        cmd=val;
    } else if(reg==PORT_IRQ_MASK) {
        assert(val==0); irq_mask++;
    } else if(reg==PORT_IRQ_STAT) {
        assert(val==1); irq_ack++;
    } else {
        assert(reg==PORT_LST_ADDR || reg==PORT_LST_ADDR_HI ||
               reg==PORT_FIS_ADDR || reg==PORT_FIS_ADDR_HI);
        assert(!(cmd & (PORT_CMD_START|PORT_CMD_LIST_ON|
                        PORT_CMD_FIS_RX|PORT_CMD_FIS_ON)));
        if(reg==PORT_LST_ADDR_HI || reg==PORT_FIS_ADDR_HI) assert(!val);
        address_writes++;
    }
}
'''
checks = r'''
static struct ahci_ctrl_s ctrl={HOST_CAP_64};
static void prepare(void) {
    now=cr_end=fr_end=address_writes=allocs=frees=irq_mask=irq_ack=timeouts=writes=0;
    fail_alloc=cr_stuck=fr_stuck=dead=0; link_at=sstatus=0;
    cmd=PORT_CMD_START|PORT_CMD_LIST_ON|PORT_CMD_FIS_RX|PORT_CMD_FIS_ON;
}
int main(void) {
    struct ahci_port_s *port;
    prepare(); port=ahci_port_alloc(&ctrl,5);
    assert(port && now==45 && address_writes==4 && allocs==4);
    assert(irq_mask && irq_ack);
    ahci_port_release(port); assert(frees==4);
    prepare(); cr_stuck=1;
    assert(!ahci_port_alloc(&ctrl,5) && !address_writes && !allocs && timeouts==1);
    assert(cmd & PORT_CMD_FIS_RX);
    prepare(); fr_stuck=1;
    assert(!ahci_port_alloc(&ctrl,5) && !address_writes && !allocs && timeouts==1);
    prepare(); dead=1;
    assert(!ahci_port_alloc(&ctrl,5) && !writes && !allocs);
    for(unsigned i=1;i<=4;i++) {
        prepare(); fail_alloc=i;
        assert(!ahci_port_alloc(&ctrl,5) && !address_writes);
        assert(frees==allocs-1);
    }
    prepare(); port=ahci_port_alloc(&ctrl,5); assert(port);
    cmd=PORT_CMD_START|PORT_CMD_LIST_ON|PORT_CMD_FIS_RX|PORT_CMD_FIS_ON;
    cr_stuck=1;
    ahci_port_release(port); assert(!frees && timeouts==1);
    cr_stuck=0; ahci_port_release(port); assert(frees==4);
    prepare(); link_at=350; sstatus=1;
    assert(ahci_wait_link(&ctrl,5)==0 && now==350);
    prepare(); sstatus=0x0b; /* reserved DET value is not 3 */
    assert(ahci_wait_link(&ctrl,5)<0 && now==AHCI_LINK_TIMEOUT);
    prepare(); dead=1;
    assert(ahci_wait_link(&ctrl,5)<0 && !now && !writes);
    puts("AHCI engine stop, DMA allocation and SATA link negotiation: 12 cases passed");
}
'''
with tempfile.TemporaryDirectory(prefix="seabios-ahci-port-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text("\n".join(defines) + harness + source[start:end] + checks)
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra",
                    "-Werror", "-Wno-pointer-to-int-cast", "-fsanitize=undefined",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=10)
