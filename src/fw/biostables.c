// Support for manipulating bios tables (pir, mptable, acpi, smbios).
//
// Copyright (C) 2008,2009  Kevin O'Connor <kevin@koconnor.net>
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "byteorder.h" // le32_to_cpu
#include "config.h" // CONFIG_*
#include "hw/pci.h" // pci_config_writeb
#include "malloc.h" // malloc_fseg
#include "memmap.h" // SYMBOL
#include "output.h" // dprintf
#include "romfile.h" // romfile_find
#include "std/acpi.h" // struct rsdp_descriptor
#include "acpi-fadt-address.h" // acpi_fadt_address
#include "acpi-root.h" // acpi_table_remaining
#include "std/mptable.h" // MPTABLE_SIGNATURE
#include "std/pirtable.h" // struct pir_header
#include "std/smbios.h" // struct smbios_21_entry_point
#include "string.h" // memcpy
#include "util.h" // copy_table
#include "x86.h" // outb

struct pir_header *PirAddr VARFSEG;
u16 PirSize VARFSEG;

static void *
copy_fseg_table(const char *name, void *pos, u32 size)
{
    void *newpos = malloc_fseg(size);
    if (!newpos) {
        warn_noalloc();
        return NULL;
    }
    dprintf(1, "Copying %s from %p to %p\n", name, pos, newpos);
    memcpy(newpos, pos, size);
    return newpos;
}

void
copy_pir(void *pos)
{
    struct pir_header *p = pos;
    if (p->signature != PIR_SIGNATURE)
        return;
    if (PirAddr)
        return;
    if (p->version != 0x0100 || p->size < sizeof(*p)
        || (p->size - sizeof(*p)) % sizeof(struct pir_slot))
        return;
    if (checksum(pos, p->size) != 0)
        return;
    PirAddr = copy_fseg_table("PIR", pos, p->size);
    if (PirAddr)
        PirSize = p->size;
}

void
copy_mptable(void *pos)
{
    struct mptable_floating_s *p = pos;
    if (p->signature != MPTABLE_SIGNATURE)
        return;
    if (!p->physaddr)
        return;
    if (checksum(pos, sizeof(*p)) != 0)
        return;
    u32 length = p->length * 16;
    u16 mpclength = ((struct mptable_config_s *)p->physaddr)->length;
    if (length + mpclength > BUILD_MAX_MPTABLE_FSEG) {
        dprintf(1, "Skipping MPTABLE copy due to large size (%d bytes)\n"
                , length + mpclength);
        return;
    }
    // Allocate final memory location.  (In theory the config
    // structure can go in high memory, but Linux kernels before
    // v2.6.30 crash with that.)
    struct mptable_floating_s *newpos = malloc_fseg(length + mpclength);
    if (!newpos) {
        warn_noalloc();
        return;
    }
    dprintf(1, "Copying MPTABLE from %p/%x to %p\n", pos, p->physaddr, newpos);
    memcpy(newpos, pos, length);
    newpos->physaddr = (u32)newpos + length;
    newpos->checksum -= checksum(newpos, sizeof(*newpos));
    memcpy((void*)newpos + length, (void*)p->physaddr, mpclength);
}


/****************************************************************
 * ACPI
 ****************************************************************/

static int
get_acpi_rsdp_length(void *pos, unsigned size)
{
    struct rsdp_descriptor *p = pos;
    u32 length = ACPI_RSDP_V1_SIZE;
    if (size < length || p->signature != RSDP_SIGNATURE
        || checksum(pos, length))
        return -1;
    if (p->revision >= 2) {
        if (size < ACPI_RSDP_V2_SIZE)
            return -1;
        length = p->length;
        if (length < ACPI_RSDP_V2_SIZE || length > size
            || length > 0x7fffffff || checksum(pos, length))
            return -1;
    }
    return length;
}

struct rsdp_descriptor *RsdpAddr;

void
copy_acpi_rsdp(void *pos)
{
    if (RsdpAddr)
        return;
    // The legacy copy interface has no source size. Copy known layouts only.
    int length = get_acpi_rsdp_length(pos, ACPI_RSDP_V2_SIZE);
    if (length < 0)
        return;
    RsdpAddr = copy_fseg_table("ACPI RSDP", pos, length);
}

void *find_acpi_rsdp(void)
{
    unsigned long start = SYMBOL(zonefseg_start);
    unsigned long end = SYMBOL(zonefseg_end);
    unsigned long pos;

    for (pos = ALIGN(start, 0x10); pos <= ALIGN_DOWN(end, 0x10); pos += 0x10)
        if (get_acpi_rsdp_length((void *)pos, end - pos) >= 0)
            return (void *)pos;

    return NULL;
}

// Retain the actual QEMU table allocation, not temporary loader metadata.
static u32 AcpiTableBase, AcpiTableSize;

void
acpi_set_table_blob(u32 base, u32 size)
{
    AcpiTableBase = base;
    AcpiTableSize = size;
}

// Check the header and full length before dereferencing or checksumming.
static struct acpi_table_header *
acpi_table_at(u64 addr, u32 signature)
{
    u32 remaining = acpi_table_remaining(AcpiTableBase, AcpiTableSize, addr);
    if (remaining < sizeof(struct acpi_table_header))
        return NULL;
    struct acpi_table_header *tbl = (void*)(u32)addr;
    if (tbl->signature != signature
        || !acpi_table_length_valid(tbl->length, remaining)
        || checksum(tbl, tbl->length))
        return NULL;
    return tbl;
}

static void *
acpi_find_root_entry(u64 addr, u32 root_signature, unsigned width,
                     u32 signature)
{
    struct acpi_table_header *root = acpi_table_at(addr, root_signature);
    if (!root)
        return NULL;
    int count = acpi_root_count(root->length, width);
    if (count < 0)
        return NULL;
    const u8 *entry = (const u8*)root + sizeof(*root);
    for (int i = 0; i < count; i++, entry += width) {
        u32 child = acpi_root_address(entry, width);
        struct acpi_table_header *tbl = acpi_table_at(child, signature);
        if (tbl)
            return tbl;
    }
    return NULL;
}

void *
find_acpi_table(u32 signature)
{
    if (!RsdpAddr || RsdpAddr->signature != RSDP_SIGNATURE)
        return NULL;

    // ACPI 1.0 RSDPs do not have extended fields.
    if (RsdpAddr->revision >= 2 && RsdpAddr->length >= ACPI_RSDP_V2_SIZE) {
        void *tbl = acpi_find_root_entry(RsdpAddr->xsdt_physical_address,
                                         XSDT_SIGNATURE, 8, signature);
        if (tbl)
            return tbl;
    }

    // Firmware fallback for ACPI 1.0 and inaccessible XSDT entries.
    return acpi_find_root_entry(RsdpAddr->rsdt_physical_address,
                                RSDT_SIGNATURE, 4, signature);
}

static struct fadt_descriptor_rev1 *
find_acpi_fadt(void)
{
    struct fadt_descriptor_rev1 *fadt = find_acpi_table(FACP_SIGNATURE);
    return fadt && fadt->length >= sizeof(*fadt) ? fadt : NULL;
}

void *
find_acpi_dsdt(void)
{
    struct fadt_descriptor_rev1 *fadt = find_acpi_fadt();
    if (!fadt)
        return NULL;
    u32 addr = acpi_fadt_address((void*)fadt, fadt->length, fadt->revision,
                                 ACPI_FADT_X_DSDT_OFFSET, fadt->dsdt);
    void *dsdt = acpi_table_at(addr, DSDT_SIGNATURE);
    if (!dsdt && addr != fadt->dsdt)
        dsdt = acpi_table_at(fadt->dsdt, DSDT_SIGNATURE);
    return dsdt;
}

u32
find_resume_vector(int *mode)
{
    *mode = ACPI_WAKE_NONE;
    struct fadt_descriptor_rev1 *fadt = find_acpi_fadt();
    if (!fadt)
        return 0;
    u32 addr = acpi_fadt_address((void*)fadt, fadt->length, fadt->revision,
                                 ACPI_FADT_X_FACS_OFFSET, fadt->firmware_ctrl);
    u32 remaining = acpi_table_remaining(AcpiTableBase, AcpiTableSize, addr);
    if (!acpi_facs_address_valid(addr, remaining))
        return 0;
    struct facs_descriptor_rev1 *facs = (void*)addr;
    dprintf(4, "facs=%p\n", facs);
    // FACS is mutable and has no ACPI table checksum.
    if (facs->signature != FACS_SIGNATURE
        || !acpi_facs_length_valid(facs->length, remaining))
        return 0;
    u32 vector = facs->firmware_waking_vector;
    if (CONFIG_ACPI)
        *mode = acpi_facs_wake_select((void*)facs, &vector);
    else if (acpi_real_wake_valid(vector))
        *mode = ACPI_WAKE_REAL;
    if (*mode == ACPI_WAKE_NONE)
        return 0;
    dprintf(4, "resume addr=%x (%s)\n", vector,
            *mode == ACPI_WAKE_FLAT32 ? "32-bit" : "real mode");
    return vector;
}

static struct acpi_20_generic_address acpi_reset_reg;
static u8 acpi_reset_val;
u32 acpi_pm1a_cnt VARFSEG;
u16 acpi_pm_base = 0xb000;

#define acpi_ga_to_bdf(addr) pci_to_bdf(0, (addr >> 32) & 0xffff, (addr >> 16) & 0xffff)

void
acpi_reboot(void)
{
    // Check it passed the sanity checks in acpi_set_reset_reg() and was set
    if (acpi_reset_reg.register_bit_width != 8)
        return;

    u64 addr = le64_to_cpu(acpi_reset_reg.address);

    dprintf(1, "ACPI hard reset %d:%llx (%x)\n",
            acpi_reset_reg.address_space_id, addr, acpi_reset_val);

    switch (acpi_reset_reg.address_space_id) {
    case 0: // System Memory
        writeb((void *)(u32)addr, acpi_reset_val);
        break;
    case 1: // System I/O
        outb(acpi_reset_val, addr);
        break;
    case 2: // PCI config space
        pci_config_writeb(acpi_ga_to_bdf(addr), addr & 0xffff, acpi_reset_val);
        break;
    }
}

static void
acpi_set_reset_reg(struct acpi_20_generic_address *reg, u8 val)
{
    if (!reg || reg->register_bit_width != 8 || reg->register_bit_offset
        || !acpi_reset_address_valid(reg->address_space_id,
                                     le64_to_cpu(reg->address)))
        return;

    acpi_reset_reg = *reg;
    acpi_reset_val = val;
}

void
find_acpi_features(void)
{
    struct fadt_descriptor_rev1 *fadt = find_acpi_fadt();
    if (!fadt)
        return;
    // The firmware uses port I/O for fixed hardware, not MMIO.
    if (fadt->revision <= 1
        || !(fadt->flags & ACPI_FADT_F_HW_REDUCED_ACPI)) {
        u32 pm_tmr = acpi_fadt_io_port((void*)fadt, fadt->length,
                                      fadt->revision, ACPI_FADT_X_PM_TMR_OFFSET,
                                      le32_to_cpu(fadt->pm_tmr_blk), 4);
        u32 pm1a_cnt = acpi_fadt_io_port((void*)fadt, fadt->length,
                                        fadt->revision, ACPI_FADT_X_PM1A_CNT_OFFSET,
                                        le32_to_cpu(fadt->pm1a_cnt_blk), 2);
        dprintf(4, "pm_tmr_blk=%x pm1a_cnt_blk=%x\n", pm_tmr, pm1a_cnt);
        if (pm_tmr && fadt->pm_tmr_len == 4)
            pmtimer_setup(pm_tmr);
        if (pm1a_cnt && fadt->pm1_cnt_len >= 2)
            acpi_pm1a_cnt = pm1a_cnt;
    }

    // Theoretically we should check the 'reset_reg_sup' flag, but Windows
    // doesn't and thus nobody seems to *set* it. If the table is large enough
    // to include it, let the sanity checks in acpi_set_reset_reg() suffice.
    if (fadt->revision > 1 && fadt->length >= 129) {
        void *p = fadt;
        acpi_set_reset_reg(p + 116, *(u8 *)(p + 128));
    }
    acpi_dsdt_parse();
}


/****************************************************************
 * SMBIOS
 ****************************************************************/

// Return the complete size of a record, including its string terminator.
// Do not inspect strings until the formatted header and length are valid.
static u32
smbios_record_size(const u8 *record, u32 remaining)
{
    const struct smbios_structure_header *hdr = (const void *)record;
    if (remaining < sizeof(*hdr) + 2 || hdr->length < sizeof(*hdr)
        || hdr->length > remaining - 2)
        return 0;
    u32 i;
    for (i = hdr->length; i < remaining - 1; i++)
        if (!record[i] && !record[i + 1])
            return i + 2;
    return 0;
}

// Iterator for each sub-table in the smbios blob.
void *
smbios_next(void *start, u32 length, void *prev)
{
    if (!start || length > ~0UL - (unsigned long)start)
        return NULL;
    u8 *bytes = start;
    u32 offset = 0;
    if (prev) {
        unsigned long pos = (unsigned long)prev;
        unsigned long base = (unsigned long)start;
        if (pos < base || pos - base >= length)
            return NULL;
        offset = pos - base;
        u32 size = smbios_record_size(bytes + offset, length - offset);
        if (!size || bytes[offset] == 127)
            return NULL;
        offset += size;
    }
    if (!smbios_record_size(bytes + offset, length - offset))
        return NULL;
    return bytes + offset;
}

void *
smbios_21_next(struct smbios_21_entry_point *smbios, void *prev)
{
    if (!smbios)
        return NULL;
    return smbios_next((void*)smbios->structure_table_address,
                       smbios->structure_table_length, prev);
}

static struct smbios_21_entry_point *SMBios21Addr;

void
copy_smbios_21(void *pos)
{
    if (SMBios21Addr)
        return;
    struct smbios_21_entry_point *p = pos;
    if (p->signature != SMBIOS_21_SIGNATURE)
        return;
    if (checksum(pos, 0x10) != 0)
        return;
    if (memcmp(p->intermediate_anchor_string, "_DMI_", 5))
        return;
    if (checksum(pos+0x10, p->length-0x10) != 0)
        return;
    SMBios21Addr = copy_fseg_table("SMBIOS", pos, p->length);
}

static struct smbios_30_entry_point *SMBios30Addr;

static int
valid_smbios_30_signature(struct smbios_30_entry_point *p)
{
    return !memcmp(p->signature, "_SM3_", 5);
}

void
copy_smbios_30(void *pos)
{
    if (SMBios30Addr)
        return;
    struct smbios_30_entry_point *p = pos;
    if (!valid_smbios_30_signature(p))
        return;
    if (checksum(pos, p->length) != 0)
        return;
    SMBios30Addr = copy_fseg_table("SMBIOS 3.0", pos, p->length);
}

void *smbios_get_tables(u32 *length)
{
    if (SMBios30Addr) {
        u32 addr32 = SMBios30Addr->structure_table_address;
        if (addr32 == SMBios30Addr->structure_table_address) {
            *length = SMBios30Addr->structure_table_max_size;
            return (void *)addr32;
        }
    }
    if (SMBios21Addr) {
        *length = SMBios21Addr->structure_table_length;
        return (void *)SMBios21Addr->structure_table_address;
    }
    return NULL;
}

static int
smbios_major_version(void)
{
    if (SMBios30Addr)
        return SMBios30Addr->smbios_major_version;
    else if (SMBios21Addr)
        return SMBios21Addr->smbios_major_version;
    else
        return 0;
}

static int
smbios_minor_version(void)
{
    if (SMBios30Addr)
        return SMBios30Addr->smbios_minor_version;
    else if (SMBios21Addr)
        return SMBios21Addr->smbios_minor_version;
    else
        return 0;
}

void
display_uuid(void)
{
    u32 smbios_len = 0;
    void *smbios_tables = smbios_get_tables(&smbios_len);
    struct smbios_type_1 *tbl = smbios_next(smbios_tables, smbios_len, NULL);
    int minlen = offsetof(struct smbios_type_1, uuid) + sizeof(tbl->uuid);
    for (; tbl; tbl = smbios_next(smbios_tables, smbios_len, tbl))
        if (tbl->header.type == 1 && tbl->header.length >= minlen) {
            u8 *uuid = tbl->uuid;
            u8 empty_uuid[sizeof(tbl->uuid)] = { 0 };
            if (memcmp(uuid, empty_uuid, sizeof(empty_uuid)) == 0)
                return;

            /*
             * According to SMBIOS v2.6 the first three fields are encoded in
             * little-endian format.  Versions prior to v2.6 did not specify
             * the encoding, but we follow dmidecode and assume big-endian
             * encoding.
             */
            if (smbios_major_version() > 2 ||
                (smbios_major_version() == 2 &&
                 smbios_minor_version() >= 6)) {
                printf("Machine UUID"
                       " %02x%02x%02x%02x"
                       "-%02x%02x"
                       "-%02x%02x"
                       "-%02x%02x"
                       "-%02x%02x%02x%02x%02x%02x\n"
                       , uuid[ 3], uuid[ 2], uuid[ 1], uuid[ 0]
                       , uuid[ 5], uuid[ 4]
                       , uuid[ 7], uuid[ 6]
                       , uuid[ 8], uuid[ 9]
                       , uuid[10], uuid[11], uuid[12]
                       , uuid[13], uuid[14], uuid[15]);
            } else {
                printf("Machine UUID"
                       " %02x%02x%02x%02x"
                       "-%02x%02x"
                       "-%02x%02x"
                       "-%02x%02x"
                       "-%02x%02x%02x%02x%02x%02x\n"
                       , uuid[ 0], uuid[ 1], uuid[ 2], uuid[ 3]
                       , uuid[ 4], uuid[ 5]
                       , uuid[ 6], uuid[ 7]
                       , uuid[ 8], uuid[ 9]
                       , uuid[10], uuid[11], uuid[12]
                       , uuid[13], uuid[14], uuid[15]);
            }

            return;
        }
}

#define set_str_field_or_skip(type, field, value)                       \
    do {                                                                \
        int size = (value != NULL) ? strlen(value) + 1 : 0;             \
        if (size > 1) {                                                 \
            memcpy(end, value, size);                                   \
            end += size;                                                \
            p->field = ++str_index;                                     \
        } else {                                                        \
            p->field = 0;                                               \
        }                                                               \
    } while (0)

static void *
smbios_new_type_0(void *start,
                  const char *vendor, const char *version, const char *date)
{
    struct smbios_type_0 *p = (struct smbios_type_0 *)start;
    char *end = (char *)start + sizeof(struct smbios_type_0);
    int str_index = 0;

    p->header.type = 0;
    p->header.length = sizeof(struct smbios_type_0);
    p->header.handle = 0;

    set_str_field_or_skip(0, vendor_str, vendor);
    set_str_field_or_skip(0, bios_version_str, version);
    p->bios_starting_address_segment = 0xe800;
    set_str_field_or_skip(0, bios_release_date_str, date);

    p->bios_rom_size = 0; /* FIXME */

    /* BIOS characteristics not supported */
    memset(p->bios_characteristics, 0, 8);
    p->bios_characteristics[0] = 0x08;

    /* Enable targeted content distribution (needed for SVVP) */
    p->bios_characteristics_extension_bytes[0] = 0;
    p->bios_characteristics_extension_bytes[1] = 4;

    p->system_bios_major_release = 0;
    p->system_bios_minor_release = 0;
    p->embedded_controller_major_release = 0xFF;
    p->embedded_controller_minor_release = 0xFF;

    *end = 0;
    end++;
    if (!str_index) {
        *end = 0;
        end++;
    }

    return end;
}

#define BIOS_NAME "SeaBIOS"
#define BIOS_DATE "04/01/2014"

/*
 * Build tables using qtables as input, adding additional type 0
 * table if necessary.
 *
 * @address and @length can't be NULL.  @max_structure_size and
 * @number_of_structures are optional and can be NULL.
 */
static int
smbios_build_tables(struct romfile_s *f_tables,
                    u64 *address, u32 *length,
                    u16 *max_structure_size,
                    u16 *number_of_structures)
{
    u32 qtables_len, need_t0 = 1;
    u8 *qtables, *tables;

    if (!*length || f_tables->size != *length || *length > 0x7fffffff)
        return 0;

    qtables = malloc_tmphigh(f_tables->size);
    if (!qtables) {
        warn_noalloc();
        return 0;
    }
    if (f_tables->copy(f_tables, qtables, f_tables->size) != (int)f_tables->size) {
        free(qtables);
        return 0;
    }
    qtables_len = f_tables->size;

    /* Validate the records even when a type 0 is already present. */
    u32 offset = 0;
    while (offset < qtables_len) {
        u32 size = smbios_record_size(qtables + offset, qtables_len - offset);
        if (!size) {
            dprintf(1, "Invalid SMBIOS structure at offset %u\n", offset);
            free(qtables);
            return 0;
        }
        if (qtables[offset] == 0)
            need_t0 = 0;
        if (qtables[offset] == 127)
            break;
        offset += size;
    }

    if (need_t0) {
        /* common case: add our own type 0, with 3 strings and 4 '\0's */
        u16 t0_len = sizeof(struct smbios_type_0) + strlen(BIOS_NAME) +
                     strlen(VERSION) + strlen(BIOS_DATE) + 4;
        if (t0_len > (0xffff - *length)) {
            dprintf(1, "Insufficient space (%d bytes) to add SMBIOS type 0 table (%d bytes)\n",
                    0xffff - *length, t0_len);
            need_t0 = 0;
        } else {
            *length += t0_len;
            if (max_structure_size && t0_len > *max_structure_size)
                *max_structure_size = t0_len;
            if (number_of_structures)
                (*number_of_structures)++;
        }
    }

    /* allocate final blob and record its address in the entry point */
    if (*length > BUILD_MAX_SMBIOS_FSEG)
        tables = malloc_high(*length);
    else
        tables = malloc_fseg(*length);
    if (!tables) {
        warn_noalloc();
        free(qtables);
        return 0;
    }
    *address = (u32)tables;

    /* populate final blob */
    if (need_t0)
        tables = smbios_new_type_0(tables, BIOS_NAME, VERSION, BIOS_DATE);
    memcpy(tables, qtables, qtables_len);
    free(qtables);
    return 1;
}

static int
smbios_21_setup_entry_point(struct romfile_s *f_tables,
                            struct smbios_21_entry_point *ep)
{
    u64 address = ep->structure_table_address;
    u32 length = ep->structure_table_length;

    if (!smbios_build_tables(f_tables,
                             &address,
                             &length,
                             &ep->max_structure_size,
                             &ep->number_of_structures))
        return 0;

    if ((u32)address != address || (u16)length != length) {
        warn_internalerror();
        return 0;
    }

    /* finalize entry point */
    ep->structure_table_address = address;
    ep->structure_table_length = length;
    ep->checksum -= checksum(ep, 0x10);
    ep->intermediate_checksum -= checksum((void *)ep + 0x10, ep->length - 0x10);

    copy_smbios_21(ep);
    return 1;
}

static int
smbios_30_setup_entry_point(struct romfile_s *f_tables,
                            struct smbios_30_entry_point *ep)
{
    if (!smbios_build_tables(f_tables,
                             &ep->structure_table_address,
                             &ep->structure_table_max_size,
                             NULL, NULL))
        return 0;

    ep->checksum -= checksum(ep, sizeof(*ep));
    copy_smbios_30(ep);
    return 1;
}

static int
smbios_romfile_setup(void)
{
    struct romfile_s *f_anchor = romfile_find("etc/smbios/smbios-anchor");
    struct romfile_s *f_tables = romfile_find("etc/smbios/smbios-tables");
    union {
        struct smbios_21_entry_point ep21;
        struct smbios_30_entry_point ep30;
    } ep;

    if (!f_anchor || !f_tables || f_anchor->size > sizeof(ep))
        return 0;

    if (f_anchor->copy(f_anchor, &ep, f_anchor->size) != (int)f_anchor->size)
        return 0;

    if (f_anchor->size == sizeof(ep.ep21) &&
        ep.ep21.signature == SMBIOS_21_SIGNATURE &&
        ep.ep21.length == sizeof(ep.ep21)) {
        return smbios_21_setup_entry_point(f_tables, &ep.ep21);
    } else if (f_anchor->size == sizeof(ep.ep30) &&
               valid_smbios_30_signature(&ep.ep30) &&
               ep.ep30.length == sizeof(ep.ep30)) {
        return smbios_30_setup_entry_point(f_tables, &ep.ep30);
    } else {
        dprintf(1, "Invalid SMBIOS signature at etc/smbios/smbios-anchor\n");
        return 0;
    }
}

void
smbios_setup(void)
{
    if (smbios_romfile_setup())
        return;
    smbios_legacy_setup();
}

void
copy_table(void *pos)
{
    copy_pir(pos);
    copy_mptable(pos);
    copy_acpi_rsdp(pos);
    copy_smbios_21(pos);
    copy_smbios_30(pos);
}
