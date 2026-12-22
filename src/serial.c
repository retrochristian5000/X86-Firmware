// 16bit code to handle serial and printer services.
//
// Copyright (C) 2008,2009  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "biosvar.h" // SET_BDA
#include "bregs.h" // struct bregs
#include "hw/serialio.h" // SEROFF_IER
#include "output.h" // debug_enter
#include "romfile.h" // romfile_loadint
#include "stacks.h" // yield
#include "util.h" // serial_setup


/****************************************************************
 * COM ports
 ****************************************************************/

// Select the ordinary UART register bank without changing the baud rate.
static int
serial_select_data(u16 port)
{
    u8 lcr = inb(port+SEROFF_LCR);
    if (lcr & SER_LCR_DLAB) {
        outb(lcr & ~SER_LCR_DLAB, port+SEROFF_LCR);
        if (inb(port+SEROFF_LCR) & SER_LCR_DLAB) {
            outb(lcr, port+SEROFF_LCR);
            return -1;
        }
    }
    return lcr;
}

static inline void
serial_restore_lcr(u16 port, u8 lcr)
{
    if (lcr & SER_LCR_DLAB)
        outb(lcr, port+SEROFF_LCR);
}

static u16
detect_serial(u16 port, u8 timeout, u8 count)
{
    if (CONFIG_DEBUG_SERIAL && port == CONFIG_DEBUG_SERIAL_PORT
        && !romfile_loadint("etc/advertise-serial-debug-port", 1))
        return 0;
    // Select IER rather than the high baud-rate divisor latch.
    int lcr = serial_select_data(port);
    if (lcr < 0)
        return 0;

    u8 ier = inb(port+SEROFF_IER);
    outb(0x00, port+SEROFF_IER);
    u8 disabled = inb(port+SEROFF_IER);
    if (disabled != 0) {
        outb(ier, port+SEROFF_IER);
        serial_restore_lcr(port, lcr);
        return 0;
    }

    // AN-491: close the PC IRQ gate while testing internal THRE status.
    // Preserve DTR/RTS and the caller's other modem control bits.
    u8 mcr = inb(port+SEROFF_MCR);
    outb(mcr & ~SER_MCR_OUT2, port+SEROFF_MCR);
    outb(SER_IER_THRE, port+SEROFF_IER);
    u8 enabled = inb(port+SEROFF_IER);

    // Ignore FIFO capability bits, including the 16750's 64-byte flag.
    int found = disabled == 0x00 && enabled == SER_IER_THRE;
    if (found) {
        u8 iir = inb(port+SEROFF_IIR) & SER_IIR_ID;
        found = iir == SER_IIR_NONE || iir == SER_IIR_THRE;
    }

    // Leave detected ports with UART interrupts disabled, as before.
    // Restore the original interrupt state if detection failed.
    outb(found ? 0x00 : ier, port+SEROFF_IER);
    outb(mcr, port+SEROFF_MCR);
    serial_restore_lcr(port, lcr);
    if (!found)
        return 0;
    SET_BDA(port_com[count], port);
    SET_BDA(com_timeout[count], timeout);
    return 1;
}

void
serial_setup(void)
{
    if (! CONFIG_SERIAL)
        return;
    dprintf(3, "init serial\n");

    u16 count = 0;
    count += detect_serial(PORT_SERIAL1, 0x0a, count);
    count += detect_serial(PORT_SERIAL2, 0x0a, count);
    count += detect_serial(PORT_SERIAL3, 0x0a, count);
    count += detect_serial(PORT_SERIAL4, 0x0a, count);
    dprintf(1, "Found %d serial ports\n", count);

    // Equipment word bits 9..11 determing # serial ports
    set_equipment_flags(0xe00, count << 9);
}

static u16
getComAddr(struct bregs *regs)
{
    if (regs->dx >= 4) {
        set_invalid(regs);
        return 0;
    }
    u16 addr = GET_BDA(port_com[regs->dx]);
    if (! addr)
        set_invalid(regs);
    return addr;
}

// The BIOS status byte reserves bit 7 for a service timeout.  The
// 16550 FIFO error summary must not be reported as a timeout.
static void
serial_status(struct bregs *regs, u16 addr)
{
    regs->ah = inb(addr+SEROFF_LSR) & 0x7f;
    regs->al = inb(addr+SEROFF_MSR);
    set_success(regs);
}

// Program the divisor and framing without changing modem control outputs.
static void
serial_init_port(struct bregs *regs, u16 addr, u8 lcr, u8 rate)
{
    u16 divisor = rate ? 0x600 >> rate : 0x417;

    outb(inb(addr+SEROFF_LCR) | SER_LCR_DLAB, addr+SEROFF_LCR);
    outb(divisor & 0xff, addr+SEROFF_DLL);
    outb(divisor >> 8, addr+SEROFF_DLH);
    outb(lcr, addr+SEROFF_LCR);
    serial_status(regs, addr);
}

// SERIAL - INITIALIZE PORT
static void
handle_1400(struct bregs *regs)
{
    u16 addr = getComAddr(regs);
    if (!addr)
        return;
    serial_init_port(regs, addr, regs->al & 0x1f, regs->al >> 5);
}

// SERIAL - WRITE CHARACTER TO PORT
static void
handle_1401(struct bregs *regs)
{
    u16 addr = getComAddr(regs);
    if (!addr)
        return;
    u32 end = irqtimer_calc_ticks(GET_BDA(com_timeout[regs->dx]));
    for (;;) {
        u8 lsr = inb(addr+SEROFF_LSR);
        if ((lsr & (SER_LSR_THRE | SER_LSR_TEMT))
            == (SER_LSR_THRE | SER_LSR_TEMT)) {
            int lcr = serial_select_data(addr);
            if (lcr < 0) {
                regs->ah = lsr | 0x80;
                break;
            }
            outb(regs->al, addr+SEROFF_DATA);
            serial_restore_lcr(addr, lcr);
            // INT 14h uses bit 7 for failure, not UART FIFO error status.
            regs->ah = lsr & 0x7f;
            break;
        }
        if (irqtimer_check(end)) {
            // Timed out - can't write data.
            regs->ah = lsr | 0x80;
            break;
        }
        yield();
    }
    set_success(regs);
}

// SERIAL - READ CHARACTER FROM PORT
static void
handle_1402(struct bregs *regs)
{
    u16 addr = getComAddr(regs);
    if (!addr)
        return;
    u32 end = irqtimer_calc_ticks(GET_BDA(com_timeout[regs->dx]));
    for (;;) {
        u8 lsr = inb(addr+SEROFF_LSR);
        if (lsr & SER_LSR_DR) {
            int lcr = serial_select_data(addr);
            if (lcr < 0) {
                regs->ah = lsr | 0x80;
                break;
            }
            regs->al = inb(addr+SEROFF_DATA);
            serial_restore_lcr(addr, lcr);
            regs->ah = lsr & 0x7f;
            break;
        }
        if (irqtimer_check(end)) {
            // Timed out - can't read data.
            regs->ah = lsr | 0x80;
            break;
        }
        yield();
    }
    set_success(regs);
}

// SERIAL - GET PORT STATUS
static void
handle_1403(struct bregs *regs)
{
    u16 addr = getComAddr(regs);
    if (!addr)
        return;
    serial_status(regs, addr);
}

// PS/2 extended initialize (INT 14h/AH=04h, RBIL tables 00307-00309).
static void
handle_1404(struct bregs *regs)
{
    u16 addr = getComAddr(regs);
    if (!addr)
        return;
    if (regs->al > 1 || regs->bh > 4 || regs->bl > 1
        || regs->ch > 3 || regs->cl > 8) {
        set_invalid(regs);
        return;
    }

    u8 lcr = regs->ch | (regs->bl << 2);
    if (regs->bh) {
        // Odd, even, mark and space parity map to LCR bits 3..5.
        lcr |= ((regs->bh - 1) << 4) | 0x08;
    }
    if (!regs->al)
        lcr |= 0x40;
    serial_init_port(regs, addr, lcr, regs->cl);
}

// PS/2 and 1993-era AMIBIOS extended modem-control register access.
static void
handle_1405(struct bregs *regs)
{
    u16 addr = getComAddr(regs);
    if (!addr)
        return;

    switch (regs->al) {
    case 0x00: // Read MCR
        break;
    case 0x01: // Write MCR; reserved bits 5..7 remain clear.
        outb(regs->bl & 0x1f, addr+SEROFF_MCR);
        break;
    default:
        set_unimplemented(regs);
        return;
    }

    regs->bl = inb(addr+SEROFF_MCR) & 0x1f;
    serial_status(regs, addr);
}

static void
handle_14XX(struct bregs *regs)
{
    set_unimplemented(regs);
}

// INT 14h Serial Communications Service Entry Point
void VISIBLE16
handle_14(struct bregs *regs)
{
    debug_enter(regs, DEBUG_HDL_14);
    if (! CONFIG_SERIAL) {
        handle_14XX(regs);
        return;
    }

    switch (regs->ah) {
    case 0x00: handle_1400(regs); break;
    case 0x01: handle_1401(regs); break;
    case 0x02: handle_1402(regs); break;
    case 0x03: handle_1403(regs); break;
    case 0x04: handle_1404(regs); break;
    case 0x05: handle_1405(regs); break;
    default:   handle_14XX(regs); break;
    }
}


/****************************************************************
 * LPT ports
 ****************************************************************/

static u16
detect_parport(u16 port, u8 timeout, u8 count)
{
    // clear input mode
    outb(inb(port+2) & 0xdf, port+2);

    outb(0xaa, port);
    if (inb(port) != 0xaa)
        // Not present
        return 0;
    SET_BDA(port_lpt[count], port);
    SET_BDA(lpt_timeout[count], timeout);
    return 1;
}

void
lpt_setup(void)
{
    if (! CONFIG_LPT)
        return;
    dprintf(3, "init lpt\n");

    // The IBM monochrome display/printer adapter is probed first, so
    // its port at 3BCh becomes LPT1 when present.
    u16 count = 0;
    count += detect_parport(PORT_LPT_MDA, 0x14, count);
    count += detect_parport(PORT_LPT1, 0x14, count);
    count += detect_parport(PORT_LPT2, 0x14, count);
    dprintf(1, "Found %d lpt ports\n", count);

    // Equipment word bits 14..15 determing # parallel ports
    set_equipment_flags(0xc000, count << 14);
}

static u16
getLptAddr(struct bregs *regs)
{
    if (regs->dx >= 3) {
        set_invalid(regs);
        return 0;
    }
    u16 addr = GET_BDA(port_lpt[regs->dx]);
    if (! addr)
        set_invalid(regs);
    return addr;
}

// INT 17 - PRINTER - WRITE CHARACTER
static void
handle_1700(struct bregs *regs)
{
    u16 addr = getLptAddr(regs);
    if (!addr)
        return;

    u32 end = irqtimer_calc_ticks(GET_BDA(lpt_timeout[regs->dx]));

    // PC/AT printer BIOS: poll the inverted BUSY input before strobing.
    // ACK is a transient pulse and can be missed by a polled BIOS.
    for (;;) {
        u8 v = inb(addr+1);
        if (v & 0x80)
            break;
        if (irqtimer_check(end)) {
            regs->ah = ((v ^ 0x48) & 0xf8) | 0x01;
            set_success(regs);
            return;
        }
        yield();
    }

    // Keep the caller's other control outputs intact, including IRQ enable.
    outb(regs->al, addr);
    u8 val8 = inb(addr+2);
    outb(val8 | 0x01, addr+2); // send strobe
    udelay(5);
    outb(val8 & ~0x01, addr+2);
    regs->ah = (inb(addr+1) ^ 0x48) & 0xf8;
    set_success(regs);
}

// INT 17 - PRINTER - INITIALIZE PORT
static void
handle_1701(struct bregs *regs)
{
    u16 addr = getLptAddr(regs);
    if (!addr)
        return;

    u8 val8 = inb(addr+2);
    outb(val8 & ~0x04, addr+2); // send init
    udelay(5);
    outb(val8 | 0x04, addr+2);

    regs->ah = (inb(addr+1) ^ 0x48) & 0xf8;
    set_success(regs);
}

// INT 17 - PRINTER - GET STATUS
static void
handle_1702(struct bregs *regs)
{
    u16 addr = getLptAddr(regs);
    if (!addr)
        return;
    regs->ah = (inb(addr+1) ^ 0x48) & 0xf8;
    set_success(regs);
}

static void
handle_17XX(struct bregs *regs)
{
    set_unimplemented(regs);
}

// INT17h : Printer Service Entry Point
void VISIBLE16
handle_17(struct bregs *regs)
{
    debug_enter(regs, DEBUG_HDL_17);
    if (! CONFIG_LPT) {
        handle_17XX(regs);
        return;
    }

    switch (regs->ah) {
    case 0x00: handle_1700(regs); break;
    case 0x01: handle_1701(regs); break;
    case 0x02: handle_1702(regs); break;
    default:   handle_17XX(regs); break;
    }
}
