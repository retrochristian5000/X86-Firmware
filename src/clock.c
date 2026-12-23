// 16bit code to handle system clocks.
//
// Copyright (C) 2008-2010  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "biosvar.h" // SET_BDA
#include "bregs.h" // struct bregs
#include "rtc-wait.h" // rtc_wait_irq_available
#include "rtc-date.h" // rtc_date_valid
#include "hw/pic.h" // pic_eoi1
#include "hw/ps2port.h" // ps2_check_event
#include "hw/rtc.h" // rtc_read
#include "hw/usb-hid.h" // usb_check_event
#include "output.h" // debug_enter
#include "stacks.h" // yield
#include "string.h" // memset
#include "util.h" // clock_setup


/****************************************************************
 * Init
 ****************************************************************/

static u32
bcd2bin(u8 val)
{
    return (val & 0xf) + ((val >> 4) * 10);
}

u8 Century VARLOW;

// Read a coherent RTC time or date without halting the clock.
// The seconds check also catches an update that completes during the read.
// For QEMU dates, include the RTC century in the same snapshot.
static int
rtc_read_triplet(u8 high, u8 middle, u8 low, u32 *value, u8 *mode)
{
    for (int i = 0; i < 3; i++) {
        if (rtc_updating())
            break;
        u8 status_b = mode ? rtc_read(CMOS_STATUS_B) : 0;
        u8 seconds = rtc_read(CMOS_RTC_SECONDS);
        u32 data = (u32)rtc_read(high) << 16;
        data |= (u32)rtc_read(middle) << 8;
        data |= rtc_read(low);
        if (CONFIG_QEMU && high == CMOS_RTC_YEAR)
            data |= (u32)rtc_read(CMOS_CENTURY) << 24;
        if (seconds == rtc_read(CMOS_RTC_SECONDS)
            && !(rtc_read(CMOS_STATUS_A) & RTC_A_UIP)
            && (!mode || !((status_b ^ rtc_read(CMOS_STATUS_B)) & RTC_B_BIN))) {
            *value = data;
            if (mode)
                *mode = status_b;
            return 0;
        }
    }
    return -1;
}

void
clock_setup(void)
{
    dprintf(3, "init timer\n");
    pit_setup();

    rtc_setup();
    u32 time;
    if (!rtc_read_triplet(CMOS_RTC_HOURS, CMOS_RTC_MINUTES,
                          CMOS_RTC_SECONDS, &time, NULL)) {
        u32 seconds = bcd2bin(time);
        u32 minutes = bcd2bin(time >> 8);
        u32 hours = bcd2bin(time >> 16);
        u32 ticks = ticks_from_ms(((hours * 60 + minutes) * 60 + seconds)
                                  * 1000);
        SET_BDA(timer_counter, ticks % TICKS_PER_DAY);
    } else {
        dprintf(1, "RTC time unavailable during clock setup\n");
        SET_BDA(timer_counter, 0);
    }

    // Only platforms without QEMU's RTC century need the fallback.
    if (!CONFIG_QEMU) {
        // Infer current century from the year.
        u8 year = rtc_read(CMOS_RTC_YEAR);
        if (year > 0x80)
            Century = 0x19;
        else
            Century = 0x20;
    }

    enable_hwirq(0, FUNC16(entry_08));
    if (CONFIG_RTC_TIMER)
        enable_hwirq(8, FUNC16(entry_70));
}


/****************************************************************
 * Standard clock functions
 ****************************************************************/

// get current clock count
static void
handle_1a00(struct bregs *regs)
{
    yield();
    u32 ticks = GET_BDA(timer_counter);
    regs->cx = ticks >> 16;
    regs->dx = ticks;
    regs->al = GET_BDA(timer_rollover);
    SET_BDA(timer_rollover, 0); // reset flag
    set_success(regs);
}

// Set Current Clock Count
static void
handle_1a01(struct bregs *regs)
{
    u32 ticks = ((u32)regs->cx << 16) | regs->dx;
    SET_BDA(timer_counter, ticks);
    SET_BDA(timer_rollover, 0); // reset flag
    // XXX - should use set_code_success()?
    regs->ah = 0;
    set_success(regs);
}

// Read CMOS Time
static void
handle_1a02(struct bregs *regs)
{
    u32 time;
    if (rtc_read_triplet(CMOS_RTC_HOURS, CMOS_RTC_MINUTES,
                         CMOS_RTC_SECONDS, &time, NULL)) {
        set_invalid(regs);
        return;
    }

    regs->dh = time;
    regs->cl = time >> 8;
    regs->ch = time >> 16;
    regs->dl = rtc_read(CMOS_STATUS_B) & RTC_B_DSE;
    regs->ah = 0;
    regs->al = regs->ch;
    set_success(regs);
}

// Set CMOS Time
static void
handle_1a03(struct bregs *regs)
{
    // Using a debugger, I notice the following masking/setting
    // of bits in Status Register B, by setting Reg B to
    // a few values and getting its value after INT 1A was called.
    //
    //        try#1       try#2       try#3
    // before 1111 1101   0111 1101   0000 0000
    // after  0110 0010   0110 0010   0000 0010
    //
    // Bit4 in try#1 flipped in hardware (forced low) due to bit7=1
    // My assumption: RegB = ((RegB & 01100000b) | 00000010b)
    if (rtc_updating()) {
        set_invalid(regs);
        return;
    }
    // Inhibit RTC updates until all three time fields have been written.
    u8 old_b = rtc_read(CMOS_STATUS_B);
    rtc_write(CMOS_STATUS_B, old_b | RTC_B_SET);
    rtc_write(CMOS_RTC_SECONDS, regs->dh);
    rtc_write(CMOS_RTC_MINUTES, regs->cl);
    rtc_write(CMOS_RTC_HOURS, regs->ch);
    // Set Daylight Savings time enabled bit to requested value
    u8 val8 = ((old_b & (RTC_B_PIE|RTC_B_AIE))
               | RTC_B_24HR | (regs->dl & RTC_B_DSE));
    rtc_write(CMOS_STATUS_B, val8);
    regs->ah = 0;
    regs->al = val8; // val last written to Reg B
    set_success(regs);
}

// Read CMOS Date
static void
handle_1a04(struct bregs *regs)
{
    regs->ah = 0;
    u32 date;
    u8 mode;
    if (rtc_read_triplet(CMOS_RTC_YEAR, CMOS_RTC_MONTH,
                         CMOS_RTC_DAY_MONTH, &date, &mode)) {
        set_invalid(regs);
        return;
    }
    // The BIOS date ABI is BCD even when CMOS stores binary.
    int binary = mode & RTC_B_BIN;
    int century = CONFIG_QEMU
        ? rtc_date_component(date >> 24, binary) : GET_LOW(Century);
    int year = rtc_date_component((date >> 16) & 0xff, binary);
    int month = rtc_date_component((date >> 8) & 0xff, binary);
    int day = rtc_date_component(date & 0xff, binary);
    if (!rtc_date_valid(century, year, month, day)) {
        set_invalid(regs);
        return;
    }
    regs->ch = century;
    regs->cl = year;
    regs->dh = month;
    regs->dl = day;
    regs->al = regs->ch;
    set_success(regs);
}

// Set CMOS Date
static void
handle_1a05(struct bregs *regs)
{
    // Using a debugger, I notice the following masking/setting
    // of bits in Status Register B, by setting Reg B to
    // a few values and getting its value after INT 1A was called.
    //
    //        try#1       try#2       try#3       try#4
    // before 1111 1101   0111 1101   0000 0010   0000 0000
    // after  0110 1101   0111 1101   0000 0010   0000 0000
    //
    // Bit4 in try#1 flipped in hardware (forced low) due to bit7=1
    // My assumption: RegB = (RegB & 01111111b)
    if (!rtc_date_valid(regs->ch, regs->cl, regs->dh, regs->dl)
        || rtc_updating()) {
        set_invalid(regs);
        return;
    }
    u8 old_b = rtc_read(CMOS_STATUS_B);
    rtc_write(CMOS_STATUS_B, old_b | RTC_B_SET);
    int binary = old_b & RTC_B_BIN;
    rtc_write(CMOS_RTC_YEAR, binary ? rtc_date_bcd_decode(regs->cl) : regs->cl);
    rtc_write(CMOS_RTC_MONTH, binary ? rtc_date_bcd_decode(regs->dh) : regs->dh);
    rtc_write(CMOS_RTC_DAY_MONTH,
              binary ? rtc_date_bcd_decode(regs->dl) : regs->dl);
    if (CONFIG_QEMU)
        rtc_write(CMOS_CENTURY,
                  binary ? rtc_date_bcd_decode(regs->ch) : regs->ch);
    else
        SET_LOW(Century, regs->ch);
    // clear halt-clock bit
    u8 val8 = old_b & ~RTC_B_SET;
    rtc_write(CMOS_STATUS_B, val8);
    regs->ah = 0;
    regs->al = val8; // AL = val last written to Reg B
    set_success(regs);
}

// Set Alarm Time in CMOS
static void
handle_1a06(struct bregs *regs)
{
    // Using a debugger, I notice the following masking/setting
    // of bits in Status Register B, by setting Reg B to
    // a few values and getting its value after INT 1A was called.
    //
    //        try#1       try#2       try#3
    // before 1101 1111   0101 1111   0000 0000
    // after  0110 1111   0111 1111   0010 0000
    //
    // Bit4 in try#1 flipped in hardware (forced low) due to bit7=1
    // My assumption: RegB = ((RegB & 01111111b) | 00100000b)
    u8 val8 = rtc_read(CMOS_STATUS_B); // Get Status Reg B
    regs->ax = 0;
    if (val8 & RTC_B_AIE) {
        // Alarm interrupt enabled already
        set_invalid(regs);
        return;
    }
    if (rtc_updating()) {
        set_invalid(regs);
        return;
    }
    // rtc_updating() may yield to IRQ8 or a DOS interrupt callback.
    // Recheck ownership and preserve the current periodic interrupt state
    // rather than overwriting it with Status B from before the wait.
    val8 = rtc_read(CMOS_STATUS_B);
    if (val8 & RTC_B_AIE) {
        set_invalid(regs);
        return;
    }
    rtc_write(CMOS_RTC_SECONDS_ALARM, regs->dh);
    rtc_write(CMOS_RTC_MINUTES_ALARM, regs->cl);
    rtc_write(CMOS_RTC_HOURS_ALARM, regs->ch);
    // enable Status Reg B alarm bit, clear halt clock bit
    rtc_write(CMOS_STATUS_B, (val8 & ~RTC_B_SET) | RTC_B_AIE);
    set_success(regs);
}

// Turn off Alarm
static void
handle_1a07(struct bregs *regs)
{
    // Using a debugger, I notice the following masking/setting
    // of bits in Status Register B, by setting Reg B to
    // a few values and getting its value after INT 1A was called.
    //
    //        try#1       try#2       try#3       try#4
    // before 1111 1101   0111 1101   0010 0000   0010 0010
    // after  0100 0101   0101 0101   0000 0000   0000 0010
    //
    // Bit4 in try#1 flipped in hardware (forced low) due to bit7=1
    // My assumption: RegB = (RegB & 01010111b)
    u8 val8 = rtc_read(CMOS_STATUS_B); // Get Status Reg B
    // clear clock-halt bit, disable alarm bit
    rtc_write(CMOS_STATUS_B, val8 & ~(RTC_B_SET|RTC_B_AIE));
    regs->ah = 0;
    regs->al = val8; // val last written to Reg B
    set_success(regs);
}

static void
handle_1abb(struct bregs *regs)
{
    if (!CONFIG_TCGBIOS)
        return;

    dprintf(DEBUG_tcg, "16: Calling tpm_interrupt_handler\n");
    call32(tpm_interrupt_handler32, MAKE_FLATPTR(GET_SEG(SS), regs), 0);
}

// Unsupported
static void
handle_1aXX(struct bregs *regs)
{
    set_unimplemented(regs);
}

// INT 1Ah Time-of-day Service Entry Point
void VISIBLE16
handle_1a(struct bregs *regs)
{
    debug_enter(regs, DEBUG_HDL_1a);
    switch (regs->ah) {
    case 0x00: handle_1a00(regs); break;
    case 0x01: handle_1a01(regs); break;
    case 0x02: handle_1a02(regs); break;
    case 0x03: handle_1a03(regs); break;
    case 0x04: handle_1a04(regs); break;
    case 0x05: handle_1a05(regs); break;
    case 0x06: handle_1a06(regs); break;
    case 0x07: handle_1a07(regs); break;
    case 0xbb: handle_1abb(regs); break;
    default:   handle_1aXX(regs); break;
    }
}

// Update main tick counter
static void
clock_update(void)
{
    u32 counter = GET_BDA(timer_counter);
    counter++;
    // compare to one days worth of timer ticks at 18.2 hz
    if (counter >= TICKS_PER_DAY) {
        // there has been a midnight rollover at this point
        counter = 0;
        SET_BDA(timer_rollover, GET_BDA(timer_rollover) + 1);
    }
    SET_BDA(timer_counter, counter);

    // Check for internal events.
    floppy_tick();
    usb_check_event();
    ps2_check_event();
    sercon_check_event();
}

// INT 08h System Timer ISR Entry Point
void VISIBLE16
handle_08(void)
{
    debug_isr(DEBUG_ISR_08);
    clock_update();

    // chain to user timer tick INT #0x1c
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.flags = F_IF;
    call16_int(0x1c, &br);

    pic_eoi1();
}

u32 last_timer_check VARLOW;

// Simulate timer irq on machines without hardware irqs
void
clock_poll_irq(void)
{
    if (CONFIG_HARDWARE_IRQ)
        return;
    if (!timer_check(GET_LOW(last_timer_check)))
        return;
    SET_LOW(last_timer_check, timer_calc(ticks_to_ms(1)));
    clock_update();
}


/****************************************************************
 * IRQ based timer
 ****************************************************************/

// Calculate the timer value at 'count' number of full timer ticks in
// the future.
u32
irqtimer_calc_ticks(u32 count)
{
    return (GET_BDA(timer_counter) + count + 1) % TICKS_PER_DAY;
}

// Return the timer value that is 'msecs' time in the future.
u32
irqtimer_calc(u32 msecs)
{
    if (!msecs)
        return GET_BDA(timer_counter);
    return irqtimer_calc_ticks(ticks_from_ms(msecs));
}

// Check if the given timer value has passed.
int
irqtimer_check(u32 end)
{
    return (((GET_BDA(timer_counter) + TICKS_PER_DAY - end) % TICKS_PER_DAY)
            < (TICKS_PER_DAY/2));
}


/****************************************************************
 * Periodic timer
 ****************************************************************/

#define RET_ECLOCKINUSE  0x83

static int
set_usertimer(u32 usecs, u16 seg, u16 offset)
{
    u32 flags = save_flags();
    irq_disable();
    int ret = 0;

    if (GET_BDA(rtc_wait_flag) & RWS_WAIT_PENDING) {
        ret = RET_ECLOCKINUSE;
        goto done;
    }
    // The BIOS RTC handler requires both PIC cascade and IRQ8.
    // Do not alter interrupt masks owned by the caller.
    if (!CONFIG_HARDWARE_IRQ || !rtc_wait_irq_available(pic_irqmask_read())) {
        ret = RET_EUNSUPPORTED;
        goto done;
    }

    // Publish a complete interval before enabling its interrupt source.
    SET_BDA(user_wait_complete_flag, SEGOFF(seg, offset));
    SET_BDA(user_wait_timeout, usecs);
    SET_BDA(rtc_wait_flag, RWS_WAIT_PENDING);
    rtc_use();
done:
    restore_flags(flags);
    return ret;
}

static void
clear_usertimer(void)
{
    u32 flags = save_flags();
    irq_disable();
    if (GET_BDA(rtc_wait_flag) & RWS_WAIT_PENDING) {
        SET_BDA(rtc_wait_flag, 0);
        rtc_release();
    }
    restore_flags(flags);
}

// Wait for CX:DX microseconds
void
handle_1586(struct bregs *regs)
{
    if (!CONFIG_RTC_TIMER) {
        set_code_unimplemented(regs, RET_EUNSUPPORTED);
        return;
    }
    // Use the rtc to wait for the specified time.
    volatile u8 statusflag = 0;
    u32 count = ((u32)regs->cx << 16) | regs->dx;
    int ret = set_usertimer(count, GET_SEG(SS), (u32)&statusflag);
    if (ret) {
        set_code_invalid(regs, ret);
        return;
    }
    while (!statusflag) {
        // A callback may change PIC masks while the wait is active.
        if (!rtc_wait_irq_available(pic_irqmask_read())) {
            clear_usertimer();
            set_code_invalid(regs, RET_EUNSUPPORTED);
            return;
        }
        yield_toirq();
    }
    set_success(regs);
}

// Set Interval requested.
static void
handle_158300(struct bregs *regs)
{
    int ret = set_usertimer(((u32)regs->cx << 16) | regs->dx,
                            regs->es, regs->bx);
    if (ret)
        set_code_invalid(regs, RET_EUNSUPPORTED);
    else
        set_success(regs);
}

// Clear interval requested
static void
handle_158301(struct bregs *regs)
{
    clear_usertimer();
    set_success(regs);
}

static void
handle_1583XX(struct bregs *regs)
{
    set_code_unimplemented(regs, RET_EUNSUPPORTED);
    regs->al--;
}

void
handle_1583(struct bregs *regs)
{
    if (!CONFIG_RTC_TIMER) {
        handle_1583XX(regs);
        return;
    }
    switch (regs->al) {
    case 0x00: handle_158300(regs); break;
    case 0x01: handle_158301(regs); break;
    default:   handle_1583XX(regs); break;
    }
}

#define USEC_PER_RTC DIV_ROUND_CLOSEST(1000000, 1024)

// int70h: IRQ8 - CMOS RTC
void VISIBLE16
handle_70(void)
{
    if (!CONFIG_RTC_TIMER)
        return;
    debug_isr(DEBUG_ISR_70);

    // Check which modes are enabled and have occurred.
    u8 registerB = rtc_read(CMOS_STATUS_B);
    u8 registerC = rtc_read(CMOS_STATUS_C);

    if (!(registerB & (RTC_B_PIE|RTC_B_AIE)))
        goto done;
    if (registerB & registerC & RTC_B_AIE) {
        // Handle Alarm Interrupt.
        struct bregs br;
        memset(&br, 0, sizeof(br));
        br.flags = F_IF;
        call16_int(0x4a, &br);
    }
    if (!(registerB & registerC & RTC_B_PIE))
        goto done;

    // Handle Periodic Interrupt.

    check_preempt();

    if (!(GET_BDA(rtc_wait_flag) & RWS_WAIT_PENDING))
        goto done;

    // Wait Interval (Int 15, AH=83) active.
    u32 time = GET_BDA(user_wait_timeout);  // Time left in microseconds.
    if (time <= USEC_PER_RTC) {
        // Done waiting - write to specified flag byte.
        struct segoff_s segoff = GET_BDA(user_wait_complete_flag);
        u16 ptr_seg = segoff.seg;
        u8 *ptr_far = (u8*)(segoff.offset+0);
        u8 oldval = GET_FARVAR(ptr_seg, *ptr_far);
        SET_FARVAR(ptr_seg, *ptr_far, oldval | 0x80);

        clear_usertimer();
    } else {
        // Continue waiting.
        time -= USEC_PER_RTC;
        SET_BDA(user_wait_timeout, time);
    }

done:
    pic_eoi_irq(8);
}
