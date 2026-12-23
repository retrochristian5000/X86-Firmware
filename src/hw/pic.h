// Helpers for working with i8259 interrupt controller.
//
// Copyright (C) 2008  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.
#ifndef __PIC_H
#define __PIC_H

#include "config.h" // CONFIG_HARDWARE_IRQ
#include "x86.h" // inb, outb

#define PORT_PIC1_CMD          0x0020
#define PORT_PIC1_DATA         0x0021
#define PORT_PIC2_CMD          0x00a0
#define PORT_PIC2_DATA         0x00a1

// PORT_PIC1 bitdefs
#define PIC1_IRQ0  (1<<0)
#define PIC1_IRQ1  (1<<1)
#define PIC1_IRQ2  (1<<2)
#define PIC1_IRQ5  (1<<5)
#define PIC1_IRQ6  (1<<6)
// PORT_PIC2 bitdefs
#define PIC2_IRQ8  (1<<8)
#define PIC2_IRQ12 (1<<12)
#define PIC2_IRQ13 (1<<13)
#define PIC2_IRQ14 (1<<14)

#define PIC_IRQMASK_DEFAULT ((u16)~PIC1_IRQ2)

#define BIOS_HWIRQ0_VECTOR 0x08
#define BIOS_HWIRQ8_VECTOR 0x70

static inline void
pic_eoi1(void)
{
    if (!CONFIG_HARDWARE_IRQ)
        return;
    // Send eoi (select OCW2 + eoi)
    outb(0x20, PORT_PIC1_CMD);
}

// In special fully nested mode the master cascade remains in service
// until the final nested slave IRQ has completed (Intel 8259A, p. 18).
static inline void
pic_eoi_cascade_if_idle(void)
{
    outb(0x0b, PORT_PIC2_CMD);
    u8 isr = inb(PORT_PIC2_CMD);
    outb(0x0a, PORT_PIC2_CMD);
    if (!isr)
        outb(0x62, PORT_PIC1_CMD);
}

static inline void
pic_eoi2(void)
{
    if (!CONFIG_HARDWARE_IRQ)
        return;
    // Send eoi (select OCW2 + eoi)
    outb(0x20, PORT_PIC2_CMD);
    pic_eoi_cascade_if_idle();
}

// A known IRQ should acknowledge only its own in-service bit.
static inline void
pic_eoi_irq(unsigned int irq)
{
    if (!CONFIG_HARDWARE_IRQ || irq >= 16)
        return;
    if (irq >= 8) {
        outb(0x60 | (irq - 8), PORT_PIC2_CMD);
        pic_eoi_cascade_if_idle();
    } else {
        outb(0x60 | irq, PORT_PIC1_CMD);
    }
}

// Also used by APM in code32seg, which does not link hw/pic.c.
static inline u16
pic_irqmask_read(void)
{
    if (!CONFIG_HARDWARE_IRQ)
        return 0;
    u8 master = inb(PORT_PIC1_DATA);
    u8 slave = inb(PORT_PIC2_DATA);
    return master | ((u16)slave << 8);
}

void pic_irqmask_write(u16 mask);
void pic_irqmask_mask(u16 off, u16 on);
void pic_reset(u8 irq0, u8 irq8);
void pic_setup(void);
void enable_hwirq(int hwirq, struct segoff_s func);

#endif // pic.h
