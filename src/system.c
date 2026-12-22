// Handler for int 0x15 "system" calls
//
// Copyright (C) 2008  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "biosvar.h" // GET_GLOBAL
#include "bregs.h" // struct bregs
#include "e820map.h" // E820_RAM
#include "hw/pic.h" // pic_reset
#include "hw/ps2port.h" // i8042_disable_a20
#include "legacy-memory.h" // legacy_88_kib
#include "malloc.h" // LegacyExtendedRam
#include "output.h" // debug_enter
#include "string.h" // memcpy_far
#include "util.h" // handle_1553
#include "x86.h" // set_a20

// Port 92 reflects only its own enable, not the combined CPU signal.
static u8
bios_a20_enabled(void)
{
    if (!CONFIG_QEMU)
        return get_a20();

    // Probe an HMA alias without writing to extended memory. Preserve the
    // conventional-memory word and prevent interrupts during the probe.
    u32 flags = save_flags();
    irq_disable();
    u16 *low = (void*)0x500;
    u16 *high = (void*)0x510;
    u16 saved = GET_FARVAR(0, *low);
    u16 sample = GET_FARVAR(0xffff, *high);
    // The two addresses can alias in hardware, although the compiler
    // sees distinct segmented lvalues. Keep the probe accesses ordered.
    barrier();
    SET_FARVAR(0, *low, (u16)~sample);
    barrier();
    u16 result = GET_FARVAR(0xffff, *high);
    barrier();
    SET_FARVAR(0, *low, saved);
    barrier();
    restore_flags(flags);
    return result == sample;
}

static void
handle_152400(struct bregs *regs)
{
    set_a20(0);
    // The keyboard controller may still hold the combined gate open.
    if (CONFIG_QEMU && bios_a20_enabled()) {
        i8042_disable_a20();
        if (bios_a20_enabled()) {
            set_code_invalid_silent(regs, RET_EUNSUPPORTED);
            return;
        }
    }
    set_code_success(regs);
}

static int
bios_a20_enable(void)
{
    set_a20(1);
    if (CONFIG_QEMU && !bios_a20_enabled()) {
        // Legacy last-writer-wins machines can have a stale fast-gate
        // latch. Reassert it even when set_a20() skipped the port write.
        // Never assert the reset bit on system control port A.
        outb((inb(PORT_A20) | A20_ENABLE_BIT) & ~A20_RESET_BIT, PORT_A20);
        return bios_a20_enabled();
    }
    return 1;
}

// Temporary BIOS moves must not take ownership of an already open gate.
// Save both the fast latch and the effective state, not just port 92.
static int
bios_a20_move_begin(u8 *fast, u8 *enabled)
{
    *fast = get_a20();
    *enabled = bios_a20_enabled();
    return *enabled || bios_a20_enable();
}

static int
bios_a20_move_end(u8 fast, u8 enabled)
{
    if (enabled)
        return !CONFIG_QEMU || bios_a20_enabled();

    set_a20(fast);
    if (CONFIG_QEMU && bios_a20_enabled()) {
        if (fast) {
            // The saved fast latch was high but the legacy CPU gate was
            // low. Restore that state via the keyboard controller.
            i8042_disable_a20();
        } else {
            // A stale low latch can also suppress the port write.
            outb(inb(PORT_A20) & ~(A20_ENABLE_BIT | A20_RESET_BIT),
                 PORT_A20);
        }
    }
    return !CONFIG_QEMU || (get_a20() == fast && !bios_a20_enabled());
}

static void
handle_152401(struct bregs *regs)
{
    if (!bios_a20_enable()) {
        set_code_invalid_silent(regs, RET_EUNSUPPORTED);
        return;
    }
    set_code_success(regs);
}

static void
handle_152402(struct bregs *regs)
{
    regs->al = bios_a20_enabled();
    set_code_success(regs);
}

static void
handle_152403(struct bregs *regs)
{
    regs->bx = 3;
    set_code_success(regs);
}

static void
handle_1524XX(struct bregs *regs)
{
    set_code_unimplemented(regs, RET_EUNSUPPORTED);
}

static void
handle_1524(struct bregs *regs)
{
    switch (regs->al) {
    case 0x00: handle_152400(regs); break;
    case 0x01: handle_152401(regs); break;
    case 0x02: handle_152402(regs); break;
    case 0x03: handle_152403(regs); break;
    default:   handle_1524XX(regs); break;
    }
}

// removable media eject
static void
handle_1552(struct bregs *regs)
{
    set_code_success(regs);
}

#define COMPAQ_ROM_REPLACEMENT_CTL 0x80c00000

static u32
gdt_desc_base(u64 desc)
{
    return ((desc >> 16) & 0x0000ffff)
        | ((desc >> 16) & 0x00ff0000)
        | ((desc >> 32) & 0xff000000);
}

// Validate an ordinary, upward-growing data descriptor for a BIOS move.
static int
move_desc_valid(u64 desc, u32 bytes, int write)
{
    u8 access = desc >> 40;
    // Present, code/data, data segment, not expand-down.
    if ((access & 0x9c) != 0x90 || (write && !(access & 2)))
        return 0;

    u32 limit = (desc & 0xffff) | ((desc >> 32) & 0xf0000);
    if (desc & GDT_G)
        limit = (limit << 12) | 0xfff;

    // Check the last byte without wrapping either the limit or base.
    return bytes && bytes - 1 <= limit
        && (u64)gdt_desc_base(desc) + bytes <= 0x100000000ull;
}

// Only consume the legacy Compaq probe on QEMU when neither byte
// overlaps a region in the firmware memory map. A real RAM transfer (or
// a reserved hardware range) must not be mistaken for shadow control.
static int
compaq_shadow_probe(u64 dst, u16 words)
{
    if (!CONFIG_QEMU || words != 1
        || gdt_desc_base(dst) != COMPAQ_ROM_REPLACEMENT_CTL)
        return 0;

    int count = GET_GLOBAL(e820_count);
    for (int i = 0; i < count; i++) {
        u64 start = GET_GLOBAL(e820_list[i].start);
        u64 size = GET_GLOBAL(e820_list[i].size);
        if (size && start < (u64)COMPAQ_ROM_REPLACEMENT_CTL + 2
            && (start >= COMPAQ_ROM_REPLACEMENT_CTL
                || size > (u64)COMPAQ_ROM_REPLACEMENT_CTL - start))
            return 0;
    }
    return 1;
}

static void
handle_1587(struct bregs *regs)
{
    // INT 15h/87h accepts at most 64 KiB (8000h words).
    if (regs->cx > 0x8000) {
        set_code_invalid_silent(regs, 0x02);
        return;
    }
    if (!regs->cx) {
        set_code_success(regs);
        return;
    }
    // The complete six-entry table must fit in the caller's segment.
    if (!legacy_buffer_fits(regs->si, 6 * sizeof(u64))) {
        set_code_invalid_silent(regs, 0x02);
        return;
    }

    u8 saved_fast, saved_enabled;
    if (!bios_a20_move_begin(&saved_fast, &saved_enabled)) {
        bios_a20_move_end(saved_fast, saved_enabled);
        set_code_invalid_silent(regs, 0x03); // A20 gate failure
        return;
    }

    // ES:SI points to descriptor table
    // offset   use     initially  comments
    // ==============================================
    // 00..07   Unused  zeros      Null descriptor
    // 08..0f   GDT     zeros      filled in by BIOS
    // 10..17   source  ssssssss   source of data
    // 18..1f   dest    dddddddd   destination of data
    // 20..27   CS      zeros      filled in by BIOS
    // 28..2f   SS      zeros      filled in by BIOS

    u64 *gdt_far = (void*)(regs->si + 0);
    u16 gdt_seg = regs->es;

    u64 dst_desc = GET_FARVAR(gdt_seg, gdt_far[3]);
    u64 src_desc = GET_FARVAR(gdt_seg, gdt_far[2]);
    u32 bytes = (u32)regs->cx * 2;
    if (!move_desc_valid(src_desc, bytes, 0)
        || !move_desc_valid(dst_desc, bytes, 1)) {
        int restored = bios_a20_move_end(saved_fast, saved_enabled);
        set_code_invalid_silent(regs, restored ? 0x02 : 0x03);
        return;
    }

    /*
     * Some HIMEM versions use INT 15h/87h to access a Compaq-specific
     * ROM replacement register. QEMU does not reclaim extended memory
     * through that register: retain the compatibility no-op for an
     * unmapped target only, after validating both move descriptors.
     */
    if (compaq_shadow_probe(dst_desc, regs->cx)) {
        dprintf(3, "Compaq ROM replacement probe ignored on QEMU\n");
        if (!bios_a20_move_end(saved_fast, saved_enabled)) {
            set_code_invalid_silent(regs, 0x03);
            return;
        }
        set_code_success(regs);
        return;
    }

    // Initialize GDT descriptor
    u32 loc = (u32)MAKE_FLATPTR(gdt_seg, gdt_far);
    SET_FARVAR(gdt_seg, gdt_far[1], GDT_DATA | GDT_LIMIT((6*sizeof(u64))-1)
               | GDT_BASE(loc));
    // Initialize CS descriptor
    u64 lim = GDT_LIMIT(0x0ffff);
    if (in_post())
        lim = GDT_GRANLIMIT(0xffffffff);
    SET_FARVAR(gdt_seg, gdt_far[4], GDT_CODE | lim | GDT_BASE(BUILD_BIOS_ADDR));
    // Initialize SS descriptor
    loc = (u32)MAKE_FLATPTR(GET_SEG(SS), 0);
    SET_FARVAR(gdt_seg, gdt_far[5], GDT_DATA | lim | GDT_BASE(loc));

    SET_SEG(ES, gdt_seg);
    u16 count = regs->cx, si = 0, di = 0;
    asm volatile(
        // Load new descriptor tables
        "  lgdtw %%es:(1<<3)(%%eax)\n"
        "  lidtw %%cs:pmode_IDT_info\n"

        // Enable protected mode
        "  movl %%cr0, %%eax\n"
        "  orl $" __stringify(CR0_PE) ", %%eax\n"
        "  movl %%eax, %%cr0\n"

        // far jump to flush CPU queue after transition to protected mode
        "  ljmpw $(4<<3), $1f\n"

        // GDT points to valid descriptor table, now load DS, ES
        "1:movw $(2<<3), %%ax\n" // 2nd descriptor in table, TI=GDT, RPL=00
        "  movw %%ax, %%ds\n"
        "  movw $(3<<3), %%ax\n" // 3rd descriptor in table, TI=GDT, RPL=00
        "  movw %%ax, %%es\n"

        // Copy forward using 32-bit transfers when possible.
        "  cld\n"
        "  testw $1, %%cx\n"
        "  jnz 3f\n"
        "  shrw $1, %%cx\n"
        "  rep movsl %%ds:(%%si), %%es:(%%di)\n"

        // Restore DS and ES segment limits to 0xffff
        "2:movw $(5<<3), %%ax\n" // 5th descriptor in table (SS)
        "  movw %%ax, %%ds\n"
        "  movw %%ax, %%es\n"

        // Disable protected mode
        "  movl %%cr0, %%eax\n"
        "  andl $~" __stringify(CR0_PE) ", %%eax\n"
        "  movl %%eax, %%cr0\n"

        // far jump to flush CPU queue after transition to real mode
        "  ljmpw $" __stringify(SEG_BIOS) ", $4f\n"

        // Slower 16bit copy method
        "3:rep movsw %%ds:(%%si), %%es:(%%di)\n"
        "  jmp 2b\n"

        // restore IDT to normal real-mode defaults
        "4:lidtw %%cs:rmode_IDT_info\n"

        // Restore %ds (from %ss)
        "  movw %%ss, %%ax\n"
        "  movw %%ax, %%ds\n"
        : "+a" (gdt_far), "+c"(count), "+m" (__segment_ES),
          "+S" (si), "+D" (di)
        :
        : "cc", "memory");

    if (!bios_a20_move_end(saved_fast, saved_enabled)) {
        set_code_invalid_silent(regs, 0x03);
        return;
    }
    set_code_success(regs);
}

// Get the amount of extended memory (above 1M)
static void
handle_1588(struct bregs *regs)
{
    // Keep the default ceiling unless the legacy OS/2 option is selected.
    regs->ax = legacy_88_os2_kib(GET_GLOBAL(LegacyExtendedRam),
                                 GET_GLOBAL(LegacyRamAbove16M),
                                 GET_GLOBAL(LegacyOs2Memory));
    set_success(regs);
}

// Phoenix big-memory query: DX:AX is contiguous KiB above 1 MiB.
static void
handle_158a(struct bregs *regs)
{
    u32 kib = GET_GLOBAL(LegacyExtendedRam) / 1024u;
    regs->ax = (u16)kib;
    regs->dx = kib >> 16;
    set_success(regs);
}

// AMI PCI BIOS extended-memory query (INT 15h/DA88h).
static void
handle_15da(struct bregs *regs)
{
    if (!CONFIG_AMI_BIOS_EXTENSIONS || regs->al != 0x88) {
        set_code_unimplemented(regs, RET_EUNSUPPORTED);
        return;
    }

    u32 kib = legacy_da88_kib(GET_GLOBAL(LegacyExtendedRam));
    regs->bx = (u16)kib;
    regs->cl = (u8)(kib >> 16);
    regs->ax = 0;
    set_success(regs);
}

// Switch to protected mode
void VISIBLE16
handle_1589(struct bregs *regs)
{
    debug_enter(regs, DEBUG_HDL_15);
    set_a20(1);

    pic_reset(regs->bl, regs->bh);

    u64 *gdt_far = (void*)(regs->si + 0);
    u16 gdt_seg = regs->es;
    SET_FARVAR(gdt_seg, gdt_far[7], GDT_CODE | GDT_LIMIT(BUILD_BIOS_SIZE-1)
               | GDT_BASE(BUILD_BIOS_ADDR));

    regs->ds = 3<<3; // 3rd gdt descriptor is %ds
    regs->es = 4<<3; // 4th gdt descriptor is %es
    regs->code.seg = 6<<3; // 6th gdt descriptor is %cs

    set_code_success(regs);

    asm volatile(
        // Load new descriptor tables
        "  lgdtw %%es:(1<<3)(%%si)\n"
        "  lidtw %%es:(2<<3)(%%si)\n"

        // Enable protected mode
        "  movl %%cr0, %%eax\n"
        "  orl $" __stringify(CR0_PE) ", %%eax\n"
        "  movl %%eax, %%cr0\n"

        // far jump to flush CPU queue after transition to protected mode
        "  ljmpw $(7<<3), $1f\n"

        // GDT points to valid descriptor table, now load SS
        "1:movw $(5<<3), %%ax\n"
        "  movw %%ax, %%ds\n"
        "  movw %%ax, %%ss\n"
        :
        : "S"(gdt_far), "m" (__segment_ES)
        : "eax", "cc");
}

// Device busy interrupt.  Called by Int 16h when no key available
static void
handle_1590(struct bregs *regs)
{
}

// Default device POST hook. An OS may intercept INT 15h to wake a waiter.
// Do not manufacture hardware completion or dereference a request block.
static void
handle_1591(struct bregs *regs)
{
    set_code_success(regs);
}

// keyboard intercept
static void
handle_154f(struct bregs *regs)
{
    set_invalid_silent(regs);
}

static void
handle_15c0(struct bregs *regs)
{
    regs->es = SEG_BIOS;
    regs->bx = (u32)&BIOS_CONFIG_TABLE;
    set_code_success(regs);
}

static void
handle_15c1(struct bregs *regs)
{
    u16 seg = get_ebda_seg();
    // Use the current BDA pointer, including a DOS-relocated EBDA.
    // Never report the IVT/BDA or a video/ROM segment as the EBDA.
    u32 base = (u32)seg << 4;
    if (base < 0x500 || base >= BUILD_LOWRAM_END) {
        set_code_invalid_silent(regs, RET_EUNSUPPORTED);
        return;
    }
    u32 bytes = (u32)GET_EBDA(seg, size) * 1024;
    if (!bytes || bytes > BUILD_LOWRAM_END - base) {
        set_code_invalid_silent(regs, RET_EUNSUPPORTED);
        return;
    }
    regs->es = seg;
    set_code_success(regs);
}

// EISA v3.10 sections 4.8.1.1-3: advertise the bus only on the
// existing QEMU Dell EISA profiles, after validating their board ID.
u32 EisaBoardId VARFSEG;
char BiosEisaSignature[4] VARFSEGFIXED(0xffd9);

// Each descriptor represents up to 64 MiB of usable RAM. Splitting into
// separate functions avoids a fixed nine-descriptor truncation and never
// exposes reserved E820 regions as system memory.
static int
eisa_memory_function(unsigned function, u32 *base, u32 *kib)
{
    unsigned count = 0;
    for (int i = 0; i < GET_GLOBAL(e820_count); i++) {
        if (GET_GLOBAL(e820_list[i].type) != E820_RAM)
            continue;
        u64 start = GET_GLOBAL(e820_list[i].start);
        u64 size = GET_GLOBAL(e820_list[i].size);
        if (start >= LEGACY_4_GIB || !size)
            continue;
        u64 end = size > LEGACY_4_GIB - start
            ? LEGACY_4_GIB : start + size;
        start = (start + 1023) & ~1023ull;
        end &= ~1023ull;
        while (start < end) {
            u32 length = end - start > 0x4000000u
                ? 0x4000000u : (u32)(end - start);
            if (count == function && base && kib) {
                *base = start;
                *kib = length >> 10;
                return 1;
            }
            count++;
            start += length;
        }
    }
    return base ? 0 : count;
}

static void
handle_15d8(struct bregs *regs)
{
    u32 id = GET_GLOBAL(EisaBoardId);
    if (!id || (regs->al != 0 && regs->al != 1)) {
        set_code_invalid_silent(regs, RET_EUNSUPPORTED);
        return;
    }
    // The QEMU EISA bus exposes 16 logical slots; only slot 0 has
    // configuration data. Do not invent entries for expansion cards.
    if (regs->cl) {
        set_code_invalid_silent(regs, regs->cl >= 16 ? 0x80 : 0x83);
        return;
    }
    unsigned count = eisa_memory_function(0, NULL, NULL);
    if (count > 255) {
        set_code_invalid_silent(regs, 0x87);
        return;
    }
    if (regs->al == 0) {
        regs->al = 0x10; // Embedded system board, readable ID
        regs->bx = regs->cx = 0; // No external configuration utility/file
        regs->dh = count;
        regs->dl = count ? 2 : 0; // Memory entries
        regs->di = id;
        regs->si = id >> 16;
        set_code_success(regs);
        return;
    }
    u32 base, kib;
    if (!eisa_memory_function(regs->ch, &base, &kib)) {
        set_code_invalid_silent(regs, 0x81);
        return;
    }
    if (!legacy_buffer_fits(regs->si, 320)) {
        set_code_invalid_silent(regs, RET_EUNSUPPORTED);
        return;
    }
    // Fixed 320-byte function record, including the seven-byte memory
    // descriptor at offset 73h. Zero size encodes exactly 64 MiB.
    u8 *buf = (void*)(u32)regs->si;
    memset_far(regs->ds, buf, 0, 320);
    for (int i = 0; i < 4; i++)
        SET_FARVAR(regs->ds, buf[i], (u8)(id >> (8 * i)));
    SET_FARVAR(regs->ds, buf[4], 0x10);
    SET_FARVAR(regs->ds, buf[0x22], 2);
    SET_FARVAR(regs->ds, buf[0x73], 1); // Writable system RAM, last entry
    SET_FARVAR(regs->ds, buf[0x74], 0x0a); // 32-bit decode/data width
    SET_FARVAR(regs->ds, buf[0x75], (u8)(base >> 8));
    SET_FARVAR(regs->ds, buf[0x76], (u8)(base >> 16));
    SET_FARVAR(regs->ds, buf[0x77], (u8)(base >> 24));
    SET_FARVAR(regs->ds, buf[0x78], (u8)kib);
    SET_FARVAR(regs->ds, buf[0x79], (u8)(kib >> 8));
    set_code_success(regs);
}

static void
handle_15e801(struct bregs *regs)
{
    // my real system sets ax and bx to 0
    // this is confirmed by Ralph Brown list
    // but syslinux v1.48 is known to behave
    // strangely if ax is set to 0
    // regs.u.r16.ax = 0;
    // regs.u.r16.bx = 0;

    // E801 describes two independent ranges, including the case of
    // a 15-16 MiB ISA hole. Neither range may cross a reserved region.
    regs->cx = legacy_e801_low_kib(GET_GLOBAL(LegacyExtendedRam));
    regs->dx = legacy_e801_high_blocks(GET_GLOBAL(LegacyRamAbove16M));

    // Set configured memory equal to extended memory
    regs->ax = regs->cx;
    regs->bx = regs->dx;

    set_success(regs);
}

// Phoenix E881h returns the E801 ranges in full 32-bit registers.
static void
handle_15e881(struct bregs *regs)
{
    regs->eax = regs->ecx =
        legacy_e801_low_kib(GET_GLOBAL(LegacyExtendedRam));
    // The cached range is intentionally limited to contiguous RAM below 4 GiB.
    regs->ebx = regs->edx = GET_GLOBAL(LegacyRamAbove16M) / 65536u;
    set_success(regs);
}

static void
handle_15e820(struct bregs *regs)
{
    u32 count = GET_GLOBAL(e820_count);
    if (regs->edx != 0x534D4150 || regs->ebx >= count
        || regs->ecx < sizeof(e820_list[0])
        || !legacy_buffer_fits(regs->di, sizeof(e820_list[0]))) {
        set_code_invalid(regs, RET_EUNSUPPORTED);
        return;
    }

    // REP MOVSB uses 16-bit offsets; reject a wrapping result buffer.
    memcpy_far(regs->es, (void*)(regs->di+0)
               , get_global_seg(), &e820_list[regs->ebx]
               , sizeof(e820_list[0]));
    if (regs->ebx == count-1)
        regs->ebx = 0;
    else
        regs->ebx++;
    regs->eax = 0x534D4150;
    regs->ecx = sizeof(e820_list[0]);
    set_success(regs);
}

static void
handle_15e8XX(struct bregs *regs)
{
    set_code_unimplemented(regs, RET_EUNSUPPORTED);
}

static void
handle_15e8(struct bregs *regs)
{
    switch (regs->al) {
    case 0x01: handle_15e801(regs); break;
    case 0x20: handle_15e820(regs); break;
    case 0x81: handle_15e881(regs); break;
    default:   handle_15e8XX(regs); break;
    }
}

static void
handle_15XX(struct bregs *regs)
{
    set_code_unimplemented(regs, RET_EUNSUPPORTED);
}

// INT 15h System Services Entry Point
void VISIBLE16
handle_15(struct bregs *regs)
{
    debug_enter(regs, DEBUG_HDL_15);
    switch (regs->ah) {
    case 0x24: handle_1524(regs); break;
    case 0x4f: handle_154f(regs); break;
    case 0x52: handle_1552(regs); break;
    case 0x53: handle_1553(regs); break;
    case 0x5f: handle_155f(regs); break;
    case 0x7f: handle_157f(regs); break;
    case 0x83: handle_1583(regs); break;
    case 0x86: handle_1586(regs); break;
    case 0x87: handle_1587(regs); break;
    case 0x88: handle_1588(regs); break;
    case 0x8a: handle_158a(regs); break;
    case 0x90: handle_1590(regs); break;
    case 0x91: handle_1591(regs); break;
    case 0xc0: handle_15c0(regs); break;
    case 0xc1: handle_15c1(regs); break;
    case 0xc2: handle_15c2(regs); break;
    case 0xd8: handle_15d8(regs); break;
    case 0xda: handle_15da(regs); break;
    case 0xe8: handle_15e8(regs); break;
    default:   handle_15XX(regs); break;
    }
}
