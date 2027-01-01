#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Model USB firmware ownership and HID interface requests after EFI GRUB."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parts = {name: (root / "src/hw" / f"usb-{name}.c").read_text()
         for name in ("ehci", "ohci", "xhci", "hid")}

def extract(name, start, end):
    text = parts[name]
    begin = text.index(start)
    return text[begin:text.index(end, begin)]

functions = [
    extract("ehci", "static int\nehci_legacy_handoff(", "// Stop schedule execution"),
    extract("ohci", "static int\nohci_legacy_handoff(", "static int\nstart_ohci("),
    extract("xhci", "static int\nxhci_legacy_handoff(", "static struct usb_xhci_s*\nxhci_controller_setup("),
    extract("hid", "static int\nset_idle(", "#define KEYREPEATWAITMS"),
]
defines = []
for name, text in parts.items():
    defines.extend(re.findall(r"^#define (?:EHCI|OHCI|XHCI)_LEGACY_[^\n]+", text, re.M))
for file in ("usb.h", "usb-ohci.h"):
    text = (root/"src/hw"/file).read_text()
    defines.extend(re.findall(r"^#define (?:USB_LEGACY_HANDOFF_TIMEOUT|OHCI_CTRL_IR|OHCI_OCR|OHCI_INTR_OC)\s+[^\n]+", text, re.M))

harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define dprintf(...) ((void)0)
struct pci_device {u16 bdf;};
struct ohci_regs {u32 control,cmdstatus,intrstatus,intrenable,intrdisable;};
struct xhci_xcap {u32 cap,data[1];};
struct usb_pipe {int unused;};
struct usb_ctrlrequest {u8 bRequestType,bRequest;u16 wValue,wIndex,wLength;};
#define USB_DIR_OUT 0
#define USB_TYPE_CLASS 0x20
#define USB_RECIP_INTERFACE 1
#define HID_REQ_SET_IDLE 0x0a
static struct usb_ctrlrequest request;
static int usb_send_default_control(struct usb_pipe *p,const struct usb_ctrlrequest*r,void*v)
{ (void)p; assert(!v); request=*r; return 0; }

static u32 pci[64], now, release_at, writes, ctlwrites, requested, warnings;
static int gone, stuck, refuse_ctl;
static struct ohci_regs ohci;
static struct xhci_xcap xhci;
static u32 timer_calc(u32 ms){return now+ms;}
static int timer_check(u32 e){return now>=e;}
static void yield(void){now++;assert(now<=2000);}
static void msleep(u32 ms){now+=ms;assert(now<=2000);}
static void warn_timeout(void){warnings++;}

static u32 pci_config_readl(u16 bdf,u32 offset)
{
    assert(bdf==1 && !(offset&3) && offset<=252);
    if(gone) return UINT32_MAX;
    if(requested && !stuck && now>=release_at && offset==0x60)
        pci[offset/4] &= ~(1u<<16);
    return pci[offset/4];
}
static void pci_config_writeb(u16 bdf,u32 offset,u8 value)
{
    assert(bdf==1 && offset==0x63 && (value&1));
    pci[offset/4]=(pci[offset/4]&0xffffff)|(u32)value<<24;
    writes++; requested=1;
}
static void pci_config_writel(u16 bdf,u32 offset,u32 value)
{
    assert(bdf==1 && offset==0x64);
    assert(!(pci[0x60/4]&(1u<<16)));
    assert(!(value&0xe03f));
    ctlwrites++; if(!refuse_ctl) pci[offset/4]=0;
}
static u32 readl(void *p)
{
    if(gone) return UINT32_MAX;
    if(requested && !stuck && now>=release_at){
        if(p==&ohci.control) ohci.control&=~(1u<<8);
        if(p==&xhci.cap) xhci.cap&=~(1u<<16);
    }
    return *(u32*)p;
}
static void writel(void *p,u32 value)
{
    if(p==&ohci.intrenable){assert(value==1u<<30);ohci.intrenable|=value;}
    else if(p==&ohci.cmdstatus){assert(value==1u<<3);requested=1;writes++;}
    else if(p==&ohci.intrdisable){assert(value==1u<<30);ohci.intrenable&=~value;}
    else if(p==&xhci.data[0]){
        assert(!(xhci.cap&(1u<<16)));
        assert(!(value&0xe011));
        assert((value&0x000e1fee)==(xhci.data[0]&0x000e1fee));
        ctlwrites++; if(!refuse_ctl) xhci.data[0]&=~0xe011u;
    }else assert(0);
}
static void writeb(void *p,u8 value)
{
    assert(p==(u8*)&xhci.cap+3 && (value&1));
    *(u8*)p=value;requested=1;writes++;
}
'''
checks = r'''
static void setup(void)
{
    memset(pci,0,sizeof pci);memset(&ohci,0,sizeof ohci);memset(&xhci,0,sizeof xhci);
    now=writes=ctlwrites=requested=warnings=0;release_at=23;gone=stuck=refuse_ctl=0;
}
int main(void)
{
    struct pci_device p={1};
    setup(); assert(!ehci_legacy_handoff(&p,0)); assert(!writes&&!ctlwrites);
    setup(); pci[0x40/4]=2|(0x60<<8);pci[0x60/4]=1|(1u<<16);pci[0x64/4]=0xe03f;
    assert(!ehci_legacy_handoff(&p,0x40<<8)); assert(writes==1&&ctlwrites==1&&now>=23&&now<=1000);
    setup();pci[0x60/4]=1|(1u<<16);stuck=1;
    assert(ehci_legacy_handoff(&p,0x60<<8)<0 && writes==1&&!ctlwrites&&now<=1000);
    setup();pci[0x60/4]=1;pci[0x64/4]=0xe03f;
    assert(!ehci_legacy_handoff(&p,0x60<<8)&&!writes&&ctlwrites==1);
    setup();pci[0x40/4]=2|(0x40<<8);
    assert(ehci_legacy_handoff(&p,0x40<<8)<0&&!writes&&!ctlwrites);
    setup();pci[0xfc/4]=1;
    assert(ehci_legacy_handoff(&p,0xfc<<8)<0&&!writes&&!ctlwrites);
    setup();assert(ehci_legacy_handoff(&p,0x41<<8)<0&&!writes);
    setup();assert(ehci_legacy_handoff(&p,UINT32_MAX)<0&&!writes);
    setup();pci[0x60/4]=1;gone=1;
    assert(ehci_legacy_handoff(&p,0x60<<8)<0&&!writes);
    setup();pci[0x60/4]=1;pci[0x64/4]=0xe03f;refuse_ctl=1;
    assert(ehci_legacy_handoff(&p,0x60<<8)<0);

    setup();assert(!ohci_legacy_handoff(&ohci)&&!writes);
    setup();ohci.control=1u<<8;
    assert(!ohci_legacy_handoff(&ohci)&&writes==1&&now>=23);
    setup();ohci.control=1u<<8;stuck=1;
    assert(ohci_legacy_handoff(&ohci)<0&&writes==1&&now<=1000&&!ohci.intrenable);
    setup();gone=1;assert(ohci_legacy_handoff(&ohci)<0&&!writes);

    setup();xhci.cap=1|(1u<<16);xhci.data[0]=0xe011|0x100|0x80000000;
    assert(!xhci_legacy_handoff(&xhci)&&writes==1&&ctlwrites==1&&now>=23);
    setup();xhci.cap=1|(1u<<16);stuck=1;
    assert(xhci_legacy_handoff(&xhci)<0&&writes==1&&!ctlwrites);
    setup();xhci.cap=1;assert(!xhci_legacy_handoff(&xhci)&&!writes&&ctlwrites==1);
    setup();gone=1;assert(xhci_legacy_handoff(&xhci)<0&&!writes);
    setup();xhci.cap=1;xhci.data[0]=0xe011;refuse_ctl=1;
    assert(xhci_legacy_handoff(&xhci)<0);

    struct usb_pipe pipe={0};
    assert(!set_idle(&pipe,33,3));
    assert(request.wIndex==3&&request.wValue==(8<<8)&&request.wLength==0);
    assert(!set_idle(&pipe,0,7)&&request.wIndex==7&&request.wValue==0);
    puts("21 USB legacy handoff and composite HID request cases passed");
}
'''
with tempfile.TemporaryDirectory(prefix="seabios-usb-handoff-") as tmp:
    c=Path(tmp)/"test.c";exe=Path(tmp)/"test"
    c.write_text("\n".join(defines)+harness+"\n".join(functions)+checks)
    subprocess.run([os.environ.get("CC","cc"),"-std=gnu11","-Wall","-Wextra","-Werror",
                    "-Wno-unused-function", "-Wno-unused-but-set-variable",
                    str(c),"-o",str(exe)],check=True)
    subprocess.run([str(exe)],check=True,timeout=10)
# The tested handshakes must be called before the operational controller is
# started or given fresh DMA structures.
for name, token, following in (("ehci","ehci_legacy_handoff(pci, hcc_params)","run_thread(configure_ehci"),
                               ("ohci","ohci_legacy_handoff(regs)","run_thread(configure_ohci"),
                               ("xhci","xhci_legacy_handoff(xcap)","return xhci;")):
    assert parts[name].index(token)<parts[name].index(following)
