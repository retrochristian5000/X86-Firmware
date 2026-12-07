// PCI config space access functions.
//
// Copyright (C) 2008  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "output.h" // dprintf
#include "pci.h" // pci_config_writel
#include "pci_regs.h" // PCI_VENDOR_ID
#include "util.h" // udelay
#include "x86.h" // outl

#define PORT_PCI_CMD           0x0cf8
#define PORT_PCI_DATA          0x0cfc

static u32 mmconfig;

/* CAM addresses only the first 256 bytes; ECAM addresses one 4 KiB function. */
static inline int
pci_reg_valid(u32 addr, unsigned size, unsigned limit)
{
    return addr <= limit - size && !(addr & (size - 1));
}

static void *mmconfig_addr(u16 bdf, u32 addr)
{
    return (void*)(mmconfig + ((u32)bdf << 12) + addr);
}

static u32 ioconfig_cmd(u16 bdf, u32 addr)
{
    return 0x80000000 | (bdf << 8) | (addr & 0xfc);
}

void pci_ioconfig_writel(u16 bdf, u32 addr, u32 val)
{
    if (!pci_reg_valid(addr, 4, 256))
        return;
    outl(ioconfig_cmd(bdf, addr), PORT_PCI_CMD);
    outl(val, PORT_PCI_DATA);
}

void pci_config_writel(u16 bdf, u32 addr, u32 val)
{
    if (!MODESEGMENT && mmconfig) {
        if (!pci_reg_valid(addr, 4, 4096))
            return;
        writel(mmconfig_addr(bdf, addr), val);
    } else {
        pci_ioconfig_writel(bdf, addr, val);
    }
}

void pci_ioconfig_writew(u16 bdf, u32 addr, u16 val)
{
    if (!pci_reg_valid(addr, 2, 256))
        return;
    outl(ioconfig_cmd(bdf, addr), PORT_PCI_CMD);
    outw(val, PORT_PCI_DATA + (addr & 2));
}

void pci_config_writew(u16 bdf, u32 addr, u16 val)
{
    if (!MODESEGMENT && mmconfig) {
        if (!pci_reg_valid(addr, 2, 4096))
            return;
        writew(mmconfig_addr(bdf, addr), val);
    } else {
        pci_ioconfig_writew(bdf, addr, val);
    }
}

void pci_ioconfig_writeb(u16 bdf, u32 addr, u8 val)
{
    if (!pci_reg_valid(addr, 1, 256))
        return;
    outl(ioconfig_cmd(bdf, addr), PORT_PCI_CMD);
    outb(val, PORT_PCI_DATA + (addr & 3));
}

void pci_config_writeb(u16 bdf, u32 addr, u8 val)
{
    if (!MODESEGMENT && mmconfig) {
        if (!pci_reg_valid(addr, 1, 4096))
            return;
        writeb(mmconfig_addr(bdf, addr), val);
    } else {
        pci_ioconfig_writeb(bdf, addr, val);
    }
}

u32 pci_ioconfig_readl(u16 bdf, u32 addr)
{
    if (!pci_reg_valid(addr, 4, 256))
        return 0xffffffffU;
    outl(ioconfig_cmd(bdf, addr), PORT_PCI_CMD);
    return inl(PORT_PCI_DATA);
}

u32 pci_config_readl(u16 bdf, u32 addr)
{
    if (!MODESEGMENT && mmconfig) {
        if (!pci_reg_valid(addr, 4, 4096))
            return 0xffffffffU;
        return readl(mmconfig_addr(bdf, addr));
    } else {
        return pci_ioconfig_readl(bdf, addr);
    }
}

u16 pci_ioconfig_readw(u16 bdf, u32 addr)
{
    if (!pci_reg_valid(addr, 2, 256))
        return 0xffff;
    outl(ioconfig_cmd(bdf, addr), PORT_PCI_CMD);
    return inw(PORT_PCI_DATA + (addr & 2));
}

u16 pci_config_readw(u16 bdf, u32 addr)
{
    if (!MODESEGMENT && mmconfig) {
        if (!pci_reg_valid(addr, 2, 4096))
            return 0xffff;
        return readw(mmconfig_addr(bdf, addr));
    } else {
        return pci_ioconfig_readw(bdf, addr);
    }
}

u8 pci_ioconfig_readb(u16 bdf, u32 addr)
{
    if (!pci_reg_valid(addr, 1, 256))
        return 0xff;
    outl(ioconfig_cmd(bdf, addr), PORT_PCI_CMD);
    return inb(PORT_PCI_DATA + (addr & 3));
}

u8 pci_config_readb(u16 bdf, u32 addr)
{
    if (!MODESEGMENT && mmconfig) {
        if (!pci_reg_valid(addr, 1, 4096))
            return 0xff;
        return readb(mmconfig_addr(bdf, addr));
    } else {
        return pci_ioconfig_readb(bdf, addr);
    }
}

void
pci_config_maskw(u16 bdf, u32 addr, u16 off, u16 on)
{
    u16 val = pci_config_readw(bdf, addr);
    val = (val & ~off) | on;
    pci_config_writew(bdf, addr, val);
}

void
pci_enable_mmconfig(u64 addr, const char *name)
{
    /* This implementation maps all 256 buses below 4 GiB. */
    mmconfig = 0;
    if (!addr)
        return;
    if (addr > 0xf0000000ULL || (addr & 0x0fffffffULL)) {
        dprintf(1, "PCIe: invalid %s mmconfig base 0x%llx\n", name, addr);
        return;
    }
    dprintf(1, "PCIe: using %s mmconfig at 0x%llx\n", name, addr);
    mmconfig = addr;
}

u8 pci_find_capability(u16 bdf, u8 cap_id, u8 cap)
{
    u16 status = pci_config_readw(bdf, PCI_STATUS);
    if (!(status & PCI_STATUS_CAP_LIST))
        return 0;

    u8 header = pci_config_readb(bdf, PCI_HEADER_TYPE) & 0x7f;
    u8 first = PCI_CAPABILITY_LIST;
    u8 min = 0x40;
    if (header == PCI_HEADER_TYPE_CARDBUS) {
        first = PCI_CB_CAPABILITY_LIST;
        min = 0x48;
    } else if (header != PCI_HEADER_TYPE_NORMAL
               && header != PCI_HEADER_TYPE_BRIDGE) {
        return 0;
    }

    if (cap && (cap < min || (cap & 3)))
        return 0;
    u8 pos = pci_config_readb(bdf, cap ? cap + PCI_CAP_LIST_NEXT : first);
    // Conventional capability headers occupy aligned dwords in 256 bytes.
    for (int i = 0; i < 48; i++) {
        pos &= ~3;
        if (pos < min || pos == cap)
            return 0;
        u16 entry = pci_config_readw(bdf, pos);
        if ((u8)entry == 0xff)
            return 0;
        if ((u8)entry == cap_id)
            return pos;
        pos = entry >> 8;
    }
    return 0;
}

// Helper function for pci_ioconfig_foreachbdf() macro - return next device
int pci_ioconfig_next(int bdf, int bus)
{
    if (pci_bdf_to_fn(bdf) == 0
        && (pci_ioconfig_readb(bdf, PCI_HEADER_TYPE) & 0x80) == 0)
        // Last found device wasn't a multi-function device - skip to
        // the next device.
        bdf += 8;
    else
        bdf += 1;

    for (;;) {
        if (bdf < (bus << 8) || bdf >= ((bus + 1) << 8))
            return -1;

        u16 v = pci_ioconfig_readw(bdf, PCI_VENDOR_ID);
        if (v != 0x0000 && v != 0xffff)
            // Device is present.
            return bdf;

        if (pci_bdf_to_fn(bdf) == 0)
            bdf += 8;
        else
            bdf += 1;
    }
}

// Helper function for foreachbdf() macro - return next device
int
pci_next(int bdf, int bus)
{
    if (pci_bdf_to_fn(bdf) == 0
        && (pci_config_readb(bdf, PCI_HEADER_TYPE) & 0x80) == 0)
        // Last found device wasn't a multi-function device - skip to
        // the next device.
        bdf += 8;
    else
        bdf += 1;

    for (;;) {
        if (bdf < (bus << 8) || bdf >= ((bus + 1) << 8))
            return -1;

        u16 v = pci_config_readw(bdf, PCI_VENDOR_ID);
        if (v != 0x0000 && v != 0xffff)
            // Device is present.
            return bdf;

        if (pci_bdf_to_fn(bdf) == 0)
            bdf += 8;
        else
            bdf += 1;
    }
}

// Check if PCI is available at all
int
pci_probe_host(void)
{
    outl(0x80000000, PORT_PCI_CMD);
    if (inl(PORT_PCI_CMD) != 0x80000000) {
        dprintf(1, "Detected non-PCI system\n");
        return -1;
    }
    return 0;
}

void
pci_reboot(void)
{
    u8 v = inb(PORT_PCI_REBOOT) & ~6;
    outb(v|2, PORT_PCI_REBOOT); /* Request hard reset */
    udelay(50);
    outb(v|6, PORT_PCI_REBOOT); /* Actually do the reset */
    udelay(50);
}
