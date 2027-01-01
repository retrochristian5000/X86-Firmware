// Multiboot interface support.
//
// Copyright (C) 2015  Vladimir Serbinenko <phcoder@gmail.com>
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "config.h" // CONFIG_*
#include "e820map.h" // e820_add
#include "malloc.h" // free
#include "output.h" // dprintf
#include "romfile.h" // romfile_add
#include "std/multiboot.h" // MULTIBOOT_*
#include "string.h" // memset
#include "util.h" // multiboot_init
#include "x86.h" // cpuid, rdmsr, wrmsr, readl, writel

struct mbfs_romfile_s {
    struct romfile_s file;
    void *data;
};

u32 __VISIBLE entry_elf_eax, entry_elf_ebx;

// All Multiboot 1 pointers refer to the 32-bit physical address space.
static int
multiboot_range32(u32 addr, u64 length)
{
    return addr && length && length <= 0x100000000ULL - addr;
}

static struct multiboot_info *
get_multiboot_info(void)
{
    if (!CONFIG_MULTIBOOT || entry_elf_eax != MULTIBOOT_BOOTLOADER_MAGIC
        || (entry_elf_ebx & 3)
        || !multiboot_range32(entry_elf_ebx, sizeof(struct multiboot_info)))
        return NULL;
    return (void *)entry_elf_ebx;
}

// EFI GRUB may leave the local APIC enabled without the legacy virtual-wire
// input that a reset/coreboot path normally establishes.  In that state the
// i8259 can be programmed correctly while IRQ0/IRQ1 never reach SeaBIOS.  The
// normal QEMU path repairs this in smp_scan(); do the equivalent here for a
// Multiboot handoff before threads and keyboard hardware are enabled.
// This file is also textually included in SeaBIOS's whole-program build.
// Keep the register offsets distinct from smp.c's memory-mapped APIC pointers.
#define MULTIBOOT_MSR_IA32_APIC_BASE          0x01b
#define MSR_IA32_APICBASE_EXTD      (1ULL << 10)
#define MSR_IA32_APICBASE_ENABLE    (1ULL << 11)
#define MSR_X2APIC_SVR              0x80f
#define MSR_X2APIC_LVT_LINT0        0x835
#define MSR_X2APIC_LVT_LINT1        0x836
#define MULTIBOOT_APIC_SVR_OFFSET                    0x0f0
#define MULTIBOOT_APIC_LINT0_OFFSET                  0x350
#define MULTIBOOT_APIC_LINT1_OFFSET                  0x360
#define APIC_SVR_ENABLE             0x0100
#define APIC_LINT0_EXTINT           0x8700
#define APIC_LINT1_NMI              0x8400

void
multiboot_setup_legacy_irqs(void)
{
    if (!get_multiboot_info() || !CONFIG_HARDWARE_IRQ)
        return;

    u32 eax, ebx, ecx, features;
    cpuid(1, &eax, &ebx, &ecx, &features);
    if (!(features & CPUID_APIC) || !(features & CPUID_MSR))
        return;

    u64 apic_base = rdmsr(MULTIBOOT_MSR_IA32_APIC_BASE);
    if (!(apic_base & MSR_IA32_APICBASE_ENABLE)) {
        // With the local APIC disabled, the legacy PIC can signal INTR
        // directly and no virtual-wire repair is needed.
        return;
    }

    if (apic_base & MSR_IA32_APICBASE_EXTD) {
        u64 svr = rdmsr(MSR_X2APIC_SVR);
        wrmsr(MSR_X2APIC_SVR, svr | APIC_SVR_ENABLE);
        wrmsr(MSR_X2APIC_LVT_LINT0, APIC_LINT0_EXTINT);
        wrmsr(MSR_X2APIC_LVT_LINT1, APIC_LINT1_NMI);
        dprintf(1, "Multiboot: restored x2APIC legacy IRQ virtual wire.\n");
        return;
    }

    u8 *base = (void *)(u32)(apic_base & 0xfffff000ULL);
    u32 svr = readl(base + MULTIBOOT_APIC_SVR_OFFSET);
    writel(base + MULTIBOOT_APIC_SVR_OFFSET, svr | APIC_SVR_ENABLE);
    writel(base + MULTIBOOT_APIC_LINT0_OFFSET, APIC_LINT0_EXTINT);
    writel(base + MULTIBOOT_APIC_LINT1_OFFSET, APIC_LINT1_NMI);
    dprintf(1, "Multiboot: restored xAPIC legacy IRQ virtual wire.\n");
}

static u32
multiboot_e820_type(u32 type)
{
    switch (type) {
    case MULTIBOOT_MEMORY_AVAILABLE:
        return E820_RAM;
    case MULTIBOOT_MEMORY_ACPI_RECLAIMABLE:
        return E820_ACPI;
    case MULTIBOOT_MEMORY_NVS:
        return E820_NVS;
    case MULTIBOOT_MEMORY_BADRAM:
        return E820_UNUSABLE;
    case MULTIBOOT_MEMORY_RESERVED:
    default:
        return E820_RESERVED;
    }
}

// Bound string reads even if GRUB supplies a damaged or unterminated
// command line. This is a firmware input limit, not a Multiboot ABI limit.
#define MULTIBOOT_STRING_LIMIT (64 * 1024)
static u32
multiboot_string_length(u32 addr)
{
    if (!addr)
        return 0;
    u32 i;
    for (i = 0; i < MULTIBOOT_STRING_LIMIT && multiboot_range32(addr, i + 1); i++)
        if (!((const char *)addr)[i])
            return i + 1; // Include the terminator.
    return 0;
}

static void
multiboot_reserve_string(u32 addr)
{
    u32 length = multiboot_string_length(addr);
    if (length)
        e820_add(addr, length, E820_RESERVED);
}

static struct multiboot_mod_list *
multiboot_modules(struct multiboot_info *mbi)
{
    if (!(mbi->flags & MULTIBOOT_INFO_MODS) || (mbi->mods_addr & 3)
        || !multiboot_range32(mbi->mods_addr,
                             (u64)mbi->mods_count * sizeof(struct multiboot_mod_list)))
        return NULL;
    return (void *)mbi->mods_addr;
}

// Validate all variable-length entries before replacing the fallback map.
static int
multiboot_import_map(struct multiboot_info *mbi)
{
    if (!(mbi->flags & MULTIBOOT_INFO_MEM_MAP)
        || !multiboot_range32(mbi->mmap_addr, mbi->mmap_length))
        return 0;

    u32 pos = mbi->mmap_addr, remaining = mbi->mmap_length;
    int populated = 0;
    while (remaining) {
        if (remaining < sizeof(u32))
            return 0;
        struct multiboot_mmap_entry *entry = (void *)pos;
        u32 payload = entry->size;
        u32 minimum = sizeof(*entry) - sizeof(entry->size);
        if (payload < minimum || payload > remaining - sizeof(u32)
            || entry->len > ~(u64)0 - entry->addr)
            return 0;
        if (entry->len)
            populated = 1;
        u32 total = payload + sizeof(entry->size);
        pos += total;
        remaining -= total;
    }

    if (!populated)
        return 0;

    // A complete bootloader map is authoritative, including gaps. Merging it
    // into the dummy 16MiB coreboot fallback invents RAM in those gaps.
    e820_count = 0;
    // If entries overlap, non-RAM classifications must take precedence over
    // usable RAM independent of the order supplied by the bootloader.
    int reserved;
    for (reserved = 0; reserved <= 1; reserved++) {
        pos = mbi->mmap_addr;
        remaining = mbi->mmap_length;
        while (remaining) {
            struct multiboot_mmap_entry *entry = (void *)pos;
            u32 total = entry->size + sizeof(entry->size);
            u32 type = multiboot_e820_type(entry->type);
            if ((type != E820_RAM) == reserved)
                e820_add(entry->addr, entry->len, type);
            pos += total;
            remaining -= total;
        }
    }
    return 1;
}

// Import the bootloader map before malloc_preinit() and protect the handoff
// even when the optional memory map is absent or invalid.
void
multiboot_preinit(void)
{
    struct multiboot_info *mbi = get_multiboot_info();
    if (!mbi)
        return;

    int map_valid = multiboot_import_map(mbi);
    if (map_valid)
        dprintf(1, "Using Multiboot memory map for RAM and DMA allocation.\n");
    else
        dprintf(1, "Multiboot: no valid memory map; retaining platform map.\n");

    e820_add(entry_elf_ebx, sizeof(*mbi), E820_RESERVED);
    if (map_valid)
        e820_add(mbi->mmap_addr, mbi->mmap_length, E820_RESERVED);

    if (mbi->flags & MULTIBOOT_INFO_CMDLINE)
        multiboot_reserve_string(mbi->cmdline);
    if (mbi->flags & MULTIBOOT_INFO_BOOT_LOADER_NAME)
        multiboot_reserve_string(mbi->boot_loader_name);

    struct multiboot_mod_list *mods = multiboot_modules(mbi);
    if (mods) {
        e820_add(mbi->mods_addr, (u64)mbi->mods_count * sizeof(*mods), E820_RESERVED);
        u32 i;
        for (i = 0; i < mbi->mods_count; i++) {
            if (mods[i].mod_start && mods[i].mod_end > mods[i].mod_start)
                e820_add(mods[i].mod_start,
                         mods[i].mod_end - mods[i].mod_start, E820_RESERVED);
            multiboot_reserve_string(mods[i].cmdline);
        }
    }
}

static int
extract_filename(char *dest, const char *src, u32 length, size_t lim)
{
    // length includes the NUL terminator. Don't read past it searching for
    // name= and don't silently truncate one romfile name into another.
    if (!length || !lim)
        return 0;
    u32 pos;
    for (pos = 0; pos + 5 < length; pos++) {
        if (pos && src[pos-1] != ' ' && src[pos-1] != '\t')
            continue;
        if (memcmp(src + pos, "name=", 5))
            continue;
        u32 start = pos + 5, end = start;
        while (end < length - 1 && src[end] != ' ' && src[end] != '\t')
            end++;
        u32 count = end - start;
        if (!count || count >= lim)
            return 0;
        memcpy(dest, src + start, count);
        dest[count] = 0;
        return 1;
    }
    return 0;
}

// Copy a file to memory
static int
mbfs_copyfile(struct romfile_s *file, void *dst, u32 maxlen)
{
    struct mbfs_romfile_s *cfile;
    cfile = container_of(file, struct mbfs_romfile_s, file);
    u32 size = cfile->file.size;
    void *src = cfile->data;

    // Not compressed.
    dprintf(3, "Copying data %d@%p to %d@%p\n", size, src, maxlen, dst);
    if (size > maxlen) {
        warn_noalloc();
        return -1;
    }
    iomemcpy(dst, src, size);
    return size;
}

// SeaVGABIOS's coreboot framebuffer backend is already able to provide INT10
// and VBE services on top of a linear framebuffer.  The VGA option ROM is a
// separate binary, though, so it cannot read entry_elf_ebx directly.  Publish
// GRUB's Multiboot framebuffer as the small coreboot table that backend already
// understands.  0x500 is outside the IVT/BDA and is only populated after all
// Multiboot modules have been copied away from the bootloader handoff data.
#define MULTIBOOT_CB_TABLE_ADDR 0x500
#define MULTIBOOT_CB_SIGNATURE 0x4f49424c // "LBIO"
#define CB_TAG_FRAMEBUFFER 0x0012

struct multiboot_cb_header {
    u32 signature;
    u32 header_bytes;
    u32 header_checksum;
    u32 table_bytes;
    u32 table_checksum;
    u32 table_entries;
};

struct multiboot_cb_framebuffer {
    u32 tag;
    u32 size;
    u64 physical_address;
    u32 x_resolution;
    u32 y_resolution;
    u32 bytes_per_line;
    u8 bits_per_pixel;
    u8 red_mask_pos;
    u8 red_mask_size;
    u8 green_mask_pos;
    u8 green_mask_size;
    u8 blue_mask_pos;
    u8 blue_mask_size;
    u8 reserved_mask_pos;
    u8 reserved_mask_size;
};

struct multiboot_cb_table {
    struct multiboot_cb_header header;
    struct multiboot_cb_framebuffer framebuffer;
};

static u16
multiboot_ipchksum(void *buf, int count)
{
    u16 *p = buf;
    u32 sum = 0;
    while (count > 1) {
        sum += *p++;
        count -= 2;
    }
    if (count)
        sum += *(u8 *)p;
    sum = (sum >> 16) + (sum & 0xffff);
    sum += sum >> 16;
    return ~sum;
}

static void
multiboot_prepare_vga(struct multiboot_info *mbi)
{
    if (!(mbi->flags & MULTIBOOT_INFO_FRAMEBUFFER_INFO)
        || mbi->framebuffer_type != MULTIBOOT_FRAMEBUFFER_TYPE_RGB
        || !mbi->framebuffer_addr || mbi->framebuffer_addr > 0xffffffff
        || !mbi->framebuffer_pitch || !mbi->framebuffer_width
        || !mbi->framebuffer_height)
        return;

    u8 bpp = mbi->framebuffer_bpp;
    if (bpp != 15 && bpp != 16 && bpp != 24 && bpp != 32)
        return;

    u8 rpos = mbi->framebuffer_red_field_position;
    u8 rsize = mbi->framebuffer_red_mask_size;
    u8 gpos = mbi->framebuffer_green_field_position;
    u8 gsize = mbi->framebuffer_green_mask_size;
    u8 bpos = mbi->framebuffer_blue_field_position;
    u8 bsize = mbi->framebuffer_blue_mask_size;
    u8 rgb_size = rsize + gsize + bsize;
    if (!rsize || !gsize || !bsize || rgb_size > bpp
        || rpos + rsize > bpp || gpos + gsize > bpp || bpos + bsize > bpp)
        return;

    u64 rmask = ((1ULL << rsize) - 1) << rpos;
    u64 gmask = ((1ULL << gsize) - 1) << gpos;
    u64 bmask = ((1ULL << bsize) - 1) << bpos;
    if ((rmask & gmask) || (rmask & bmask) || (gmask & bmask))
        return;

    u32 bypp = (bpp + 7) / 8;
    u64 minimum_pitch = (u64)mbi->framebuffer_width * bypp;
    u64 framebuffer_size = (u64)mbi->framebuffer_pitch
                           * mbi->framebuffer_height;
    if (mbi->framebuffer_pitch < minimum_pitch
        || mbi->framebuffer_addr + framebuffer_size > 0x100000000ULL)
        return;

    u8 used_end = rpos + rsize;
    if (used_end < gpos + gsize)
        used_end = gpos + gsize;
    if (used_end < bpos + bsize)
        used_end = bpos + bsize;
    u8 reserved_size = bpp - rgb_size;

    struct multiboot_cb_table *table = (void *)MULTIBOOT_CB_TABLE_ADDR;
    memset(table, 0, sizeof(*table));
    table->header.signature = MULTIBOOT_CB_SIGNATURE;
    table->header.header_bytes = sizeof(table->header);
    table->header.table_bytes = sizeof(table->framebuffer);
    table->header.table_entries = 1;

    table->framebuffer.tag = CB_TAG_FRAMEBUFFER;
    table->framebuffer.size = sizeof(table->framebuffer);
    table->framebuffer.physical_address = mbi->framebuffer_addr;
    table->framebuffer.x_resolution = mbi->framebuffer_width;
    table->framebuffer.y_resolution = mbi->framebuffer_height;
    table->framebuffer.bytes_per_line = mbi->framebuffer_pitch;
    table->framebuffer.bits_per_pixel = bpp;
    table->framebuffer.red_mask_pos = rpos;
    table->framebuffer.red_mask_size = rsize;
    table->framebuffer.green_mask_pos = gpos;
    table->framebuffer.green_mask_size = gsize;
    table->framebuffer.blue_mask_pos = bpos;
    table->framebuffer.blue_mask_size = bsize;
    table->framebuffer.reserved_mask_pos = used_end;
    table->framebuffer.reserved_mask_size = reserved_size;

    table->header.table_checksum = multiboot_ipchksum(
        &table->framebuffer, sizeof(table->framebuffer));
    table->header.header_checksum = multiboot_ipchksum(
        &table->header, sizeof(table->header));

    dprintf(1, "Using Multiboot framebuffer @ %llx %dx%d with %d bpp (%d stride).\n",
            mbi->framebuffer_addr, mbi->framebuffer_width,
            mbi->framebuffer_height, bpp, mbi->framebuffer_pitch);
}

void
multiboot_init(void)
{
    struct multiboot_info *mbi = get_multiboot_info();
    if (!mbi)
        return;
    dprintf(1, "multiboot: eax=%x, ebx=%x\n", entry_elf_eax, entry_elf_ebx);
    dprintf(1, "mbptr=%p\n", mbi);
    dprintf(1, "flags=0x%x, mods=0x%x, mods_c=%d\n", mbi->flags, mbi->mods_addr,
            mbi->mods_count);
    struct multiboot_mod_list *mod = multiboot_modules(mbi);
    if (mod) {
        u32 i;
        for (i = 0; i < mbi->mods_count; i++) {
            struct mbfs_romfile_s *cfile;
            u8 *copy;
            u32 len;
            u32 cmdlen = multiboot_string_length(mod[i].cmdline);
            if (!cmdlen || !mod[i].mod_start || mod[i].mod_end <= mod[i].mod_start)
                continue;
            len = mod[i].mod_end - mod[i].mod_start;
            // romfile copy reports a signed int length.
            if (len > 0x7fffffff)
                continue;
            cfile = malloc_tmp(sizeof(*cfile));
            if (!cfile) {
                warn_noalloc();
                continue;
            }
            memset(cfile, 0, sizeof(*cfile));
            dprintf(1, "module %s, size 0x%x\n", (char *)mod[i].cmdline, len);
            if (!extract_filename(cfile->file.name, (char *)mod[i].cmdline,
                                  cmdlen, sizeof(cfile->file.name))) {
                free(cfile);
                continue;
            }
            dprintf(1, "assigned file name <%s>\n", cfile->file.name);
            cfile->file.size = len;
            copy = malloc_tmp(len);
            if (!copy) {
                warn_noalloc();
                free(cfile);
                continue;
            }
            memcpy(copy, (void *)mod[i].mod_start, len);
            cfile->file.copy = mbfs_copyfile;
            cfile->data = copy;
            romfile_add(&cfile->file);
        }
    }

    multiboot_prepare_vga(mbi);
}

// Only a real Multiboot launch may consume this optional GRUB hint. The
// actual PCI enumeration still reads live configuration space and never
// invents devices from the bitmap.
static int
multiboot_pci_bitmap_maxbus(const u8 *record, int size)
{
    if (!record || size != 40 || memcmp(record, "WHPB", 4)
        || record[4] != 1 || record[5] != 40 || record[6] || record[7])
        return -1;
    int bus;
    for (bus = 255; bus >= 0; bus--)
        if (record[8 + bus / 8] & (1U << (bus % 8)))
            return bus;
    return -1;
}

int
multiboot_pci_maxbus(void)
{
    if (!get_multiboot_info())
        return -1;
    struct romfile_s *file = romfile_find("etc/whp-pci-buses");
    u8 record[40];
    if (!file || file->size != sizeof(record)
        || file->copy(file, record, sizeof(record)) != sizeof(record))
        return -1;
    int limit = multiboot_pci_bitmap_maxbus(record, sizeof(record));
    if (limit >= 0)
        dprintf(1, "Multiboot: PCI segment 0 discovery hint through bus %02x.\n", limit);
    return limit;
}
