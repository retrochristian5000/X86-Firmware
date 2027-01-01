// Option rom scanning code.
//
// Copyright (C) 2008  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "bregs.h" // struct bregs
#include "config.h" // CONFIG_*
#include "farptr.h" // FLATPTR_TO_SEG
#include "biosvar.h" // GET_IVT
#include "hw/pci.h" // pci_config_readl
#include "hw/pcidevice.h" // foreachpci
#include "hw/pci_ids.h" // PCI_CLASS_DISPLAY_VGA
#include "hw/pci_regs.h" // PCI_ROM_ADDRESS
#include "malloc.h" // rom_confirm
#include "output.h" // dprintf
#include "romfile.h" // romfile_loadint
#include "stacks.h" // farcall16big
#include "std/optionrom.h" // struct rom_header
#include "std/pnpbios.h" // PNP_SIGNATURE
#include "string.h" // memset
#include "util.h" // get_pnp_offset
#include "tcgbios.h" // tpm_*

static int EnforceChecksum, S3ResumeVga, RunPCIroms;


/****************************************************************
 * Helper functions
 ****************************************************************/

// Execute a given option rom.
static void
__callrom(struct rom_header *rom, u16 offset, u16 ax)
{
    u16 seg = FLATPTR_TO_SEG(rom);
    dprintf(1, "Running option rom at %04x:%04x\n", seg, offset);

    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.flags = F_IF;
    br.ax = ax;
    br.bx = 0xffff;
    br.dx = 0xffff;
    br.es = SEG_BIOS;
    br.di = get_pnp_offset();
    br.code = SEGOFF(seg, offset);
    start_preempt();
    farcall16big(&br);
    finish_preempt();
    if (CONFIG_ROM_SIZE > 128)
        dprintf(1, "Option ROM returned from %04x:%04x\n", seg, offset);
}

// Execute a given option rom at the standard entry vector.
void
callrom(struct rom_header *rom, u16 bdf)
{
    __callrom(rom, OPTION_ROM_INITVECTOR, bdf);
}

// Execute a BCV option rom registered via add_bcv().
void
call_bcv(u16 seg, u16 ip, u16 ax)
{
    __callrom(MAKE_FLATPTR(seg, 0), ip, ax);
}

// Check the header before accessing the image body.
static u32
rom_image_size(struct rom_header *rom, u32 available)
{
    if (available < sizeof(*rom) ||
        rom->signature != OPTION_ROM_SIGNATURE || !rom->size)
        return 0;
    u32 len = rom->size * 512u;
    if (len > available) {
        error_printf("Option ROM size exceeds available image bytes\n");
        return 0;
    }
    return len;
}

// Check the copied image once, rather than checksum slow PCI MMIO reads.
static int
is_valid_rom(struct rom_header *rom, u32 available)
{
    u32 len = rom_image_size(rom, available);
    if (!len)
        return 0;
    dprintf(6, "Checking rom %p (sig %x size %d)\n"
            , rom, rom->signature, rom->size);
    u8 sum = checksum(rom, len);
    if (sum != 0) {
        if (EnforceChecksum) {
            error_printf("Found option rom with bad checksum: loc=%p len=%d sum=%x\n"
                         , rom, len, sum);
            return 0;
        }
        warn_printf("Found option rom with bad checksum: loc=%p len=%d sum=%x\n"
                    , rom, len, sum);
    }
    return 1;
}

// Check optional structures against the current resident image.
static int
rom_has_range(u32 len, u32 offset, u32 size)
{
    return offset <= len && size <= len - offset;
}

static struct pnp_data *
get_pnp_at(struct rom_header *rom, u16 offset)
{
    u32 len = rom->size * 512;
    if (!offset || !rom_has_range(len, offset, sizeof(struct pnp_data)))
        return NULL;
    struct pnp_data *pnp = (void*)((u8*)rom + offset);
    u32 plen = pnp->len * 16u;
    if (pnp->signature != PNP_SIGNATURE || pnp->revision != 1
        || plen < sizeof(*pnp) || !rom_has_range(len, offset, plen)
        || checksum(pnp, plen))
        return NULL;
    return pnp;
}

static struct pnp_data *
get_pnp_rom(struct rom_header *rom)
{
    return get_pnp_at(rom, rom->pnpoffset);
}

// Reject cyclic chains before registering any boot vectors. A valid
// prefix can end at a missing or invalid next header, but not repeat.
static u32
pnp_chain_count(struct rom_header *rom, struct pnp_data *pnp)
{
    u32 count = 0, budget = rom->size * 512u / sizeof(*pnp);
    while (pnp && count < budget) {
        count++;
        pnp = get_pnp_at(rom, pnp->nextoffset);
    }
    return pnp ? 0 : count;
}

// A bounded string is needed for the boot menu and diagnostic output.
static u16
rom_productname(struct rom_header *rom, struct pnp_data *pnp)
{
    u32 len = rom->size * 512;
    u16 offset = pnp->productname;
    u32 i;
    if (!offset)
        return 0;
    for (i = offset; i < len; i++)
        if (!((u8*)rom)[i])
            return offset;
    return 0;
}

// Check if a valid option rom has a pci struct; return it if so.
static struct pci_data *
get_pci_rom(struct rom_header *rom, u32 available)
{
    if (!rom->pcioffset ||
        !rom_has_range(available, rom->pcioffset, sizeof(struct pci_data)))
        return NULL;
    struct pci_data *pd = (void*)((u8*)rom + rom->pcioffset);
    if (pd->signature != PCI_ROM_SIGNATURE)
        return NULL;
    if (rom->pcioffset & 3)
        warn_printf("Found unaligned PCI rom (vd=%04x:%04x)\n"
                , pd->vendor, pd->device);
    return pd;
}

// PCI Firmware 3.0 sections 5.1.2-5.1.3: a shared image can
// advertise additional device IDs for the same vendor.  On older
// revisions this field is VPD, not a device-list offset.
static int
pci_rom_matches_device(struct rom_header *rom, struct pci_data *pd,
                       u32 image_size, struct pci_device *pci)
{
    if (pd->vendor != pci->vendor || pd->type != PCIROM_CODETYPE_X86 ||
        !rom_has_range(image_size, rom->pcioffset, sizeof(*pd)))
        return 0;
    if (pd->drevision >= 3 &&
        (pd->dlen < 0x1c ||
         !rom_has_range(image_size, rom->pcioffset, pd->dlen)))
        return 0;
    if (pd->device == pci->device)
        return 1;
    if (pd->drevision < 3 || !pd->vitaldata || pd->vitaldata < pd->dlen)
        return 0;

    u32 offset = (u32)rom->pcioffset + pd->vitaldata;
    int match = 0;
    // The list is little-endian and must terminate within this image.
    // Do not read the next image or accept a truncated identifier.
    while (rom_has_range(image_size, offset, sizeof(u16))) {
        const u8 *entry = (u8*)rom + offset;
        u16 id = entry[0] | (entry[1] << 8);
        if (!id)
            return match;
        if (id == pci->device)
            match = 1;
        offset += sizeof(u16);
    }
    return 0;
}

static int
raid_pci_rom_matches(struct rom_header *rom, u32 available,
                     struct pci_device *pci)
{
    if (!rom_image_size(rom, available))
        return 0;
    struct pci_data *pd = get_pci_rom(rom, available);
    if (!pd)
        return 0;
    u32 image_size = pd->ilen * 512u;
    return image_size <= available && rom_image_size(rom, image_size)
        && pci_rom_matches_device(rom, pd, image_size, pci);
}

/*
 * A PCI Cirrus VGA override must describe the same PCI function as
 * its filename. Do not run a mismatched image over the legacy VGA
 * registers and then publish it as the selected PCI adapter.
 */
static int
cirrus_pci_rom_matches(struct rom_header *rom, u32 available,
                       struct pci_device *pci)
{
    u32 len = rom_image_size(rom, available);
    if (!len)
        return 0;
    struct pci_data *pd = get_pci_rom(rom, len);
    return pd && pd->vendor == pci->vendor && pd->device == pci->device
        && pd->class_hi == pci->class && pd->class_lo == pci->prog_if
        && pd->type == PCIROM_CODETYPE_X86
        && pd->dlen >= sizeof(*pd)
        && rom_has_range(len, rom->pcioffset, pd->dlen)
        && pd->ilen * 512u >= len && pd->ilen * 512u <= available;
}

// Run rom init code and note rom size.
static int
init_optionrom(struct rom_header *rom, u16 bdf, int isvga)
{
    // All callers have copied a structurally bounded image into this area.
    if ((u32)rom > rom_get_max() ||
        !is_valid_rom(rom, rom_get_max() - (u32)rom))
        return -1;
    u32 initial = rom->size * 512u;
    struct rom_header *newrom = rom_reserve(initial);
    if (!newrom) {
        warn_noalloc();
        return -1;
    }
    if (newrom != rom)
        memmove(newrom, rom, rom->size * 512);

    tpm_option_rom(newrom, rom->size * 512);

    if (isvga || get_pnp_rom(newrom))
        // Only init vga and PnP roms here.
        callrom(newrom, bdf);

    // INIT may shrink the resident image or discard it entirely, but it
    // cannot enlarge the reservation made before calling the ROM.
    if (newrom->size * 512u > initial) {
        warn_printf("Option ROM reported a resident size larger than INIT\n");
        newrom->size = initial / 512;
    }
    u32 resident = newrom->size * 512;
    if (rom_confirm(resident))
        return -1;
    // Clear the released image tail before another ROM uses the space.
    // Do not touch bytes beyond the original initialization image.
    memset((u8*)newrom + resident, 0, initial - resident);
    if (CONFIG_ROM_SIZE > 128)
        dprintf(1, "Option ROM resident at %05x: %u bytes (INIT %u)\n",
                (u32)newrom, resident, initial);
    return 0;
}

#define RS_PCIROM (1LL<<33)
#define RS_PNP_INIT (1LL<<34)

static void
setRomSource(u64 *sources, struct rom_header *rom, u64 source)
{
    if (sources)
        sources[((u32)rom - BUILD_ROM_START) / OPTION_ROM_ALIGN] = source;
}

static u16
getRomBDF(u64 *sources, struct rom_header *rom)
{
    u64 source = sources[((u32)rom - BUILD_ROM_START) / OPTION_ROM_ALIGN];

    if (source & RS_PCIROM)
        return ((struct pci_device*)(u32)source)->bdf;
    return 0;
}

static int
getRomPriority(u64 *sources, struct rom_header *rom, int instance)
{
    u64 source = sources[((u32)rom - BUILD_ROM_START) / OPTION_ROM_ALIGN];
    if (!source)
        return -1;
    if (source & RS_PCIROM)
        return bootprio_find_pci_rom((void*)(u32)source, instance);
    struct romfile_s *file = (void*)(u32)source;
    return bootprio_find_named_rom(file->name, instance);
}


/****************************************************************
 * Roms in CBFS
 ****************************************************************/

static struct rom_header *
deploy_romfile(struct romfile_s *file)
{
    u32 size = file->size;
    if (size < sizeof(struct rom_header))
        return NULL;
    struct rom_header *rom = rom_reserve(size);
    if (!rom) {
        warn_noalloc();
        return NULL;
    }
    int ret = file->copy(file, rom, size);
    if (ret < 0 || (u32)ret != size || !rom_image_size(rom, size)) {
        memset(rom, 0, size);
        return NULL;
    }
    return rom;
}

// Run all roms in a given CBFS directory.
static void
run_file_roms(const char *prefix, int isvga, u64 *sources)
{
    struct romfile_s *file = NULL;
    for (;;) {
        file = romfile_findprefix(prefix, file);
        if (!file)
            break;
        struct rom_header *rom = deploy_romfile(file);
        if (rom) {
            setRomSource(sources, rom, (u32)file |
                         (get_pnp_rom(rom) ? RS_PNP_INIT : 0));
            init_optionrom(rom, 0, isvga);
        }
    }
}


/****************************************************************
 * PCI roms
 ****************************************************************/

// Verify device is a vga device with legacy address decoding enabled.
int
is_pci_vga(struct pci_device *pci)
{
    if (pci->class != PCI_CLASS_DISPLAY_VGA)
        return 0;
    u16 cmd = pci_config_readw(pci->bdf, PCI_COMMAND);
    if (!(cmd & PCI_COMMAND_IO && cmd & PCI_COMMAND_MEMORY))
        return 0;
    while (pci->parent) {
        pci = pci->parent;
        u16 bridgecmd = pci_config_readw(pci->bdf, PCI_COMMAND);
        u32 ctrl = pci_config_readb(pci->bdf, PCI_BRIDGE_CONTROL);
        if (!(ctrl & PCI_BRIDGE_CTL_VGA) ||
            (bridgecmd & (PCI_COMMAND_IO | PCI_COMMAND_MEMORY)) !=
            (PCI_COMMAND_IO | PCI_COMMAND_MEMORY))
            return 0;
    }
    return 1;
}

// Copy a rom to its permanent location below 1MiB
static struct rom_header *
copy_rom(struct rom_header *rom)
{
    u32 romsize = rom->size * 512;
    struct rom_header *newrom = rom_reserve(romsize);
    if (!newrom) {
        warn_noalloc();
        return NULL;
    }
    dprintf(4, "Copying option rom (size %d) from %p to %p\n"
            , romsize, rom, newrom);
    iomemcpy(newrom, rom, romsize);
    return newrom;
}

// Map the option rom of a given PCI device.
static struct rom_header *
map_pcirom(struct pci_device *pci)
{
    dprintf(6, "Attempting to map option rom on dev %pP\n", pci);

    if ((pci->header_type & 0x7f) != PCI_HEADER_TYPE_NORMAL) {
        dprintf(6, "Skipping non-normal pci device (type=%x)\n"
                , pci->header_type);
        return NULL;
    }

    u16 bdf = pci->bdf;
    u32 original = pci_config_readl(bdf, PCI_ROM_ADDRESS);
    u16 command = pci_config_readw(bdf, PCI_COMMAND);
    if (original == 0xffffffff || command == 0xffff)
        return NULL;
    int changed_memory = 0;
    u32 orig = original & PCI_ROM_ADDRESS_MASK;
    pci_config_writel(bdf, PCI_ROM_ADDRESS, ~PCI_ROM_ADDRESS_ENABLE);
    u32 sz = pci_config_readl(bdf, PCI_ROM_ADDRESS);

    dprintf(6, "Option rom sizing returned %x %x\n", orig, sz);
    if (!sz || sz == 0xffffffff)
        goto fail;
    u32 remaining = -(sz & (u32)PCI_ROM_ADDRESS_MASK);
    if (!remaining || (remaining & (remaining - 1)) ||
        (orig & (remaining - 1)) || remaining - 1 > ~orig)
        goto fail;

    if (orig == sz || (u32)(orig + 4*1024*1024) < 20*1024*1024) {
        // Don't try to map to a pci addresses at its max, in the last
        // 4MiB of ram, or the first 16MiB of ram.
        dprintf(6, "Preset rom address doesn't look valid\n");
        goto fail;
    }

    // A loader may leave PCI memory decoding disabled.  Enable it
    // only for the ROM read, without claiming a native driver or
    // enabling bus mastering on the controller.
    if (!(command & PCI_COMMAND_MEMORY)) {
        changed_memory = 1;
        pci_config_writew(bdf, PCI_COMMAND, command | PCI_COMMAND_MEMORY);
        u16 readback = pci_config_readw(bdf, PCI_COMMAND);
        if (readback == 0xffff || !(readback & PCI_COMMAND_MEMORY))
            goto fail;
    }

    // Looks like a rom - enable it.
    pci_config_writel(bdf, PCI_ROM_ADDRESS, orig | PCI_ROM_ADDRESS_ENABLE);
    u32 mapped = pci_config_readl(bdf, PCI_ROM_ADDRESS);
    if (mapped == 0xffffffff ||
        (mapped & (PCI_ROM_ADDRESS_MASK | PCI_ROM_ADDRESS_ENABLE))
        != (orig | PCI_ROM_ADDRESS_ENABLE))
        goto fail;

    struct rom_header *rom = (void*)orig;
    for (;;) {
        dprintf(5, "Inspecting possible rom at %p (vd=%04x:%04x bdf=%pP)\n"
                , rom, pci->vendor, pci->device, pci);
        if (remaining < sizeof(*rom))
            goto fail;
        if (rom->signature != OPTION_ROM_SIGNATURE) {
            dprintf(6, "No option rom signature (got %x)\n", rom->signature);
            goto fail;
        }
        struct pci_data *pd = get_pci_rom(rom, remaining);
        if (! pd) {
            dprintf(6, "No valid pci signature found\n");
            goto fail;
        }

        u32 image_size = pd->ilen * 512u;
        if (!image_size || image_size > remaining ||
            !rom_has_range(image_size, rom->pcioffset, sizeof(*pd)))
            goto fail;

        if (pci_rom_matches_device(rom, pd, image_size, pci)) {
            if (!rom_image_size(rom, image_size))
                goto fail;
            break;
        }
        dprintf(6, "Didn't match dev/ven (got %04x:%04x) or type (got %d)\n"
                , pd->vendor, pd->device, pd->type);
        if (pd->indicator & 0x80) {
            dprintf(6, "No more images left\n");
            goto fail;
        }
        remaining -= image_size;
        if (!remaining)
            goto fail;
        rom = (void*)((u8*)rom + image_size);
    }

    rom = copy_rom(rom);
    pci_config_writel(bdf, PCI_ROM_ADDRESS, original);
    if (changed_memory)
        pci_config_writew(bdf, PCI_COMMAND, command);
    return rom;
fail:
    // Not valid - restore original and exit.
    pci_config_writel(bdf, PCI_ROM_ADDRESS, original);
    if (changed_memory)
        pci_config_writew(bdf, PCI_COMMAND, command);
    return NULL;
}

static int boot_irq_captured(void)
{
    return GET_IVT(0x19).segoff != FUNC16(entry_19_official).segoff;
}

static void boot_irq_restore(void)
{
    struct segoff_s seabios;

    seabios = FUNC16(entry_19_official);
    SET_IVT(0x19, seabios);
}

// Track the resident PCI VGA image and the BDF passed to its INIT code.
struct rom_header *VgaROM;
static u16 VgaROMBDF;

// Return zero only when no image was deployed. Once an INIT has been
// attempted, do not try another legacy VGA ROM over potentially live hooks.
static int
init_pcirom(struct pci_device *pci, int isvga, u64 *sources)
{
    dprintf(4, "Attempting to init PCI bdf %pP (vd %04x:%04x)\n"
            , pci, pci->vendor, pci->device);

    char fname[17];
    snprintf(fname, sizeof(fname), "pci%04x,%04x.rom"
             , pci->vendor, pci->device);
    struct romfile_s *file = romfile_find(fname);
    struct rom_header *rom = NULL;
    if (file) {
        if (isvga)
            dprintf(1, "VGA ROM: loading fw_cfg image %s size=%u\n",
                    fname, file->size);
        rom = deploy_romfile(file);
        if (rom && pci->class == PCI_CLASS_STORAGE_RAID
            && !raid_pci_rom_matches(rom, file->size, pci)) {
            warn_printf("PCI RAID %pP: rejecting mismatched ROM override\n", pci);
            memset(rom, 0, file->size);
            rom = NULL;
        }
        if (rom && isvga && pci->vendor == PCI_VENDOR_ID_CIRRUS
            && pci->class == PCI_CLASS_DISPLAY_VGA
            && !cirrus_pci_rom_matches(rom, file->size, pci)) {
            warn_printf("PCI Cirrus VGA %pP: rejecting mismatched ROM override\n",
                        pci);
            memset(rom, 0, file->size);
            rom = NULL;
        }
    }
    if (!rom && (!file || (isvga && pci->vendor == PCI_VENDOR_ID_CIRRUS
                           && pci->class == PCI_CLASS_DISPLAY_VGA))
        && (RunPCIroms > 1 || (RunPCIroms == 1 && isvga))) {
        if (isvga)
            dprintf(1, "VGA ROM: loading PCI expansion ROM BAR\n");
        rom = map_pcirom(pci);
    }
    if (!rom) {
        if (isvga && (file || RunPCIroms > 0))
            warn_printf("PCI VGA %pP: no usable option ROM\n", pci);
        else if (isvga)
            dprintf(3, "PCI VGA %pP: option ROM execution disabled\n", pci);
        return 0;
    }
    if (CONFIG_ROM_SIZE > 128)
        dprintf(1, "PCI option ROM %pP %04x:%04x at %05x, image=%u bytes\n",
                pci, pci->vendor, pci->device, (u32)rom, rom->size * 512u);
    int irq_was_captured = boot_irq_captured();
    int had_pnp = !!get_pnp_rom(rom);
    setRomSource(sources, rom, RS_PCIROM | (u32)pci |
                 (had_pnp ? RS_PNP_INIT : 0));
    int ret = init_optionrom(rom, pci->bdf, isvga);
    if (CONFIG_ROM_SIZE > 128 && ret)
        error_printf("PCI option ROM initialization failed at %pP\n", pci);
    if (isvga && !ret && rom->size) {
        VgaROM = rom;
        VgaROMBDF = pci->bdf;
    }
    if (boot_irq_captured() && !irq_was_captured &&
        !file && !isvga && had_pnp) {
        // This PCI ROM captured INT 19h despite advertising PnP support.
        // Its original product name may no longer be resident.
        dprintf(1, "PnP option ROM %pP captured INT 19h, restoring\n", pci);
        boot_irq_restore();
    }
    return 1;
}


/****************************************************************
 * Non-VGA option rom init
 ****************************************************************/

void
optionrom_setup(void)
{
    if (! CONFIG_OPTIONROMS)
        return;

    dprintf(1, "Scan for option roms\n");
    u64 sources[(BUILD_BIOS_ADDR - BUILD_ROM_START) / OPTION_ROM_ALIGN];
    memset(sources, 0, sizeof(sources));
    u32 post_vga = rom_get_last();

    // Find and deploy PCI roms.
    struct pci_device *pci;
    foreachpci(pci) {
        if (pci->class == PCI_CLASS_DISPLAY_VGA ||
            pci->class == PCI_CLASS_DISPLAY_OTHER ||
            pci->have_driver)
            continue;
        if (!init_pcirom(pci, 0, sources)
            && pci->class == PCI_CLASS_STORAGE_RAID)
            dprintf(1, "PCI RAID %pP: no usable legacy option ROM; "
                    "leaving array mode unchanged\n", pci);
    }

    // Find and deploy CBFS roms not associated with a device.
    run_file_roms("genroms/", 0, sources);
    rom_reserve(0);

    // All option roms found and deployed - now build BEV/BCV vectors.

    u32 pos = post_vga;
    while (pos < rom_get_last()) {
        struct rom_header *rom = (void*)pos;
        // The source image was checksummed before INIT. DDIM ROMs may
        // modify their resident image or shrink it while initializing.
        u32 len = rom_image_size(rom, rom_get_last() - pos);
        if (!len) {
            pos += OPTION_ROM_ALIGN;
            continue;
        }
        pos += ALIGN(len, OPTION_ROM_ALIGN);
        u64 source = sources[((u32)rom - BUILD_ROM_START) / OPTION_ROM_ALIGN];
        struct pnp_data *pnp = get_pnp_rom(rom);
        if (!pnp) {
            // Never run a PnP INIT twice if it removed its expansion
            // header during initialization.
            if (!(source & RS_PNP_INIT))
                boot_add_bcv(FLATPTR_TO_SEG(rom), OPTION_ROM_INITVECTOR, 0
                             , getRomPriority(sources, rom, 0)
                             , getRomBDF(sources, rom));
            continue;
        }
        // PnP BIOS 1.0A: AX bit 2 requests an IPL (INT 13h) connection
        // on ISA. PCI ROMs retain the PFA from INIT, not from BCV.
        u16 bcv_ax = source & RS_PCIROM ? 0 : 4;
        int instance = 0;
        u32 budget = pnp_chain_count(rom, pnp);
        while (pnp && budget--) {
            u16 desc = rom_productname(rom, pnp);
            // PnP device type 01h/01h: mass storage, IDE (CD-ROM boot).
            if (pnp->bev && !pnp->bcv && pnp->bev < len)
                boot_add_bev(FLATPTR_TO_SEG(rom), pnp->bev, desc
                             , getRomPriority(sources, rom, instance++)
                             , pnp->type_lo == 0x01
                               && (pnp->type_hi & 0xff) == 0x01);
            else if (pnp->bcv && !pnp->bev && pnp->bcv < len)
                boot_add_bcv(FLATPTR_TO_SEG(rom), pnp->bcv, desc
                             , getRomPriority(sources, rom, instance++)
                             , bcv_ax);
            // A non-bootable function may precede a bootable function.
            pnp = get_pnp_at(rom, pnp->nextoffset);
        }
    }
}


/****************************************************************
 * VGA init
 ****************************************************************/

int ScreenAndDebug;

static void try_setup_display_other(void)
{
    struct pci_device *pci;

    dprintf(1, "No VGA found, scan for other display\n");

    foreachpci(pci) {
        if (pci->class != PCI_CLASS_DISPLAY_OTHER)
            continue;
        // The expansion ROM BAR requires PCI memory decoding. Enable
        // it before mapping, and restore the original command on failure.
        u16 cmd = pci_config_readw(pci->bdf, PCI_COMMAND);
        pci_config_writew(pci->bdf, PCI_COMMAND,
                          cmd | PCI_COMMAND_IO | PCI_COMMAND_MEMORY);
        struct rom_header *rom = map_pcirom(pci);
        if (!rom) {
            pci_config_writew(pci->bdf, PCI_COMMAND, cmd);
            continue;
        }
        dprintf(1, "Other display found at %pP\n", pci);
        int ret = init_optionrom(rom, pci->bdf, 1);
        if (ret && CONFIG_ROM_SIZE > 128)
            error_printf("Display option ROM initialization failed at %pP\n",
                    pci);
        if (!ret && rom->size) {
            VgaROM = rom;
            VgaROMBDF = pci->bdf;
        }
        return;
    }
}

// Call into vga code to turn on console.
void
vgarom_setup(void)
{
    int have_vga = 0;

    // Screen output must remain observable even without option ROMs.
    dprintf(1, "VGA ROM: loading screen-and-debug setting\n");
    ScreenAndDebug = romfile_loadint("etc/screen-and-debug", 1);
    dprintf(1, "VGA ROM: screen-and-debug=%d\n", ScreenAndDebug);
    if (! CONFIG_OPTIONROMS)
        return;

    dprintf(1, "Scan for VGA option rom\n");

    // Load some config settings that impact VGA.
    EnforceChecksum = romfile_loadint("etc/optionroms-checksum", 1);
    S3ResumeVga = romfile_loadint("etc/s3-resume-vga-init", CONFIG_QEMU);
    RunPCIroms = romfile_loadint("etc/pci-optionrom-exec", 2);

    dprintf(1, "VGA ROM: policy checksum=%d s3=%d pci=%d\n",
            EnforceChecksum, S3ResumeVga, RunPCIroms);

    // Clear only reclaimed space, never an installed ROM or live firmware.
    u32 start = rom_get_last(), limit = rom_get_max();
    dprintf(1, "VGA ROM: clearing unused shadow %x-%x (exclusive)\n",
            start, limit);
    memset((void*)start, 0, limit - start);
    dprintf(1, "VGA ROM: shadow clear returned\n");

    // Find and deploy PCI VGA rom.
    struct pci_device *pci;
    foreachpci(pci) {
        if (!is_pci_vga(pci))
            continue;
        vgahook_setup(pci);
        dprintf(1, "PCI VGA candidate %pP id=%04x:%04x\n",
                pci, pci->vendor, pci->device);
        if (init_pcirom(pci, 1, NULL)) {
            have_vga = 1;
            break;
        }
    }
    if (!have_vga)
        try_setup_display_other();

    // Unassociated VGA ROMs are a fallback, not a second adapter.
    // Even a failed PCI INIT may have installed live interrupt hooks.
    if (!have_vga && !VgaROM) {
        u32 file_start = rom_get_last();
        run_file_roms("vgaroms/", 1, NULL);
        if (rom_get_last() != file_start) {
            VgaROM = (void*)file_start;
            VgaROMBDF = 0;
        }
    }
    rom_reserve(0);
    if (VgaROM)
        dprintf(1, "VGA resident ROM %p, BDF %04x\n", VgaROM, VgaROMBDF);
}

void
s3_resume_vga(void)
{
    if (!S3ResumeVga)
        return;
    if (!VgaROM || !is_valid_rom(VgaROM, BUILD_BIOS_ADDR - (u32)VgaROM))
        return;
    callrom(VgaROM, VgaROMBDF);
}
