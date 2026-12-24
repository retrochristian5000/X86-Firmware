// Code to load disk image and start system boot.
//
// Copyright (C) 2008-2013  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "block.h" // struct drive_s
#include "boot-signature.h" // boot_disk_requires_signature
#include "bregs.h" // struct bregs
#include "config.h" // CONFIG_*
#include "fw/paravirt.h" // qemu_cfg_show_boot_menu
#include "hw/pci.h" // pci_bdf_to_*
#include "hw/pcidevice.h" // struct pci_device
#include "hw/rtc.h" // rtc_read
#include "hw/usb.h" // struct usbdevice_s
#include "list.h" // hlist_node
#include "malloc.h" // free
#include "output.h" // dprintf
#include "romfile.h" // romfile_loadint
#include "std/disk.h" // struct mbr_s
#include "string.h" // memset
#include "util.h" // irqtimer_calc
#include "tcgbios.h" // tpm_*

/****************************************************************
 * Helper search functions
 ****************************************************************/

// See if 'str' starts with 'glob' - if glob contains an '*' character
// it will match any number of characters in str that aren't a '/' or
// the next glob character.
static char *
glob_prefix(const char *glob, const char *str)
{
    for (;;) {
        if (!*glob && (!*str || *str == '/'))
            return (char*)str;
        if (*glob == '*') {
            if (!*str || *str == '/' || *str == glob[1])
                glob++;
            else
                str++;
            continue;
        }
        if (*glob != *str)
            return NULL;
        glob++;
        str++;
    }
}

#define FW_PCI_DOMAIN "/pci@i0cf8"

static char *
build_pci_path(char *buf, int max, const char *devname, struct pci_device *pci)
{
    // Build the string path of a bdf - for example: /pci@i0cf8/isa@1,2
    char *p = buf;
    if (pci->parent) {
        p = build_pci_path(p, max, "pci-bridge", pci->parent);
    } else {
        p += snprintf(p, buf+max-p, "%s", FW_PCI_DOMAIN);
        if (pci->rootbus)
            p += snprintf(p, buf+max-p, ",%x", pci->rootbus);
    }

    int dev = pci_bdf_to_dev(pci->bdf), fn = pci_bdf_to_fn(pci->bdf);
    p += snprintf(p, buf+max-p, "/%s@%x", devname, dev);
    if (fn)
        p += snprintf(p, buf+max-p, ",%x", fn);
    return p;
}

static char *
build_scsi_path(char *buf, int max,
                struct pci_device *pci, int target, int lun)
{
    // Build the string path of a scsi drive - for example:
    // /pci@i0cf8/scsi@5/channel@0/disk@1,0
    char *p;
    p = build_pci_path(buf, max, "*", pci);
    p += snprintf(p, buf+max-p, "/*@0/*@%x,%x", target, lun);
    return p;
}

static char *
build_ata_path(char *buf, int max,
               struct pci_device *pci, int chanid, int slave)
{
    // Build the string path of an ata drive - for example:
    // /pci@i0cf8/ide@1,1/drive@1/disk@0
    char *p;
    p = build_pci_path(buf, max, "*", pci);
    p += snprintf(p, buf+max-p, "/drive@%x/disk@%x", chanid, slave);
    return p;
}


/****************************************************************
 * Boot device logical geometry
 ****************************************************************/

typedef struct BootDeviceLCHS {
    char *name;
    u32 lcyls;
    u32 lheads;
    u32 lsecs;
} BootDeviceLCHS;

static BootDeviceLCHS *BiosGeometry VARVERIFY32INIT;
static int BiosGeometryCount;

// Parse the three decimal fields emitted by QEMU's bios-geometry file.
static char *
parse_u32(char *cur, u32 *n)
{
    u32 m = 0;
    if (!cur || *cur < '0' || *cur > '9')
        return NULL;
    while ('0' <= *cur && *cur <= '9') {
        u32 digit = *cur - '0';
        if (m > (0xffffffffu - digit) / 10u)
            return NULL;
        m = 10 * m + digit;
        cur++;
    }
    if (*cur && *cur != ' ' && *cur != '\t' && *cur != '\r')
        return NULL;
    while (*cur == ' ' || *cur == '\t' || *cur == '\r')
        cur++;
    *n = m;
    return cur;
}

static int
parse_bios_geometry(BootDeviceLCHS *d, char *values)
{
    u32 cylinders, heads, sectors;
    values = parse_u32(values, &cylinders);
    values = parse_u32(values, &heads);
    values = parse_u32(values, &sectors);
    if (!values || *values || !cylinders || !heads || heads > 255
        || !sectors || sectors > 63)
        return -1;

    // The existing logical geometry policy caps cylinders at 1024.
    // Apply it before narrowing the 32-bit host values to 16 bits.
    d->lcyls = cylinders > 1024 ? 1024 : cylinders;
    d->lheads = heads;
    d->lsecs = sectors;
    return 0;
}

static void
loadBiosGeometry(void)
{
    if (!CONFIG_HOST_BIOS_GEOMETRY)
        return;
    char *f = romfile_loadfile("bios-geometry", NULL);
    if (!f)
        return;

    int i = 0;
    BiosGeometryCount = 1;
    while (f[i]) {
        if (f[i] == '\n')
            BiosGeometryCount++;
        i++;
    }
    BiosGeometry = malloc_tmphigh(BiosGeometryCount * sizeof(BootDeviceLCHS));
    if (!BiosGeometry) {
        warn_noalloc();
        free(f);
        BiosGeometryCount = 0;
        return;
    }

    dprintf(1, "bios geometry:\n");
    i = 0;
    do {
        BootDeviceLCHS *d = &BiosGeometry[i];
        d->name = f;
        f = strchr(f, '\n');
        if (f)
            *(f++) = '\0';
        char *chs_values = strchr(d->name, ' ');
        if (chs_values)
            *(chs_values++) = '\0';
        d->lcyls = d->lheads = d->lsecs = 0;
        if (chs_values) {
            while (*chs_values == ' ' || *chs_values == '\t')
                chs_values++;
        }
        if (parse_bios_geometry(d, chs_values)) {
            dprintf(1, "Ignoring invalid BIOS geometry for %s\n", d->name);
        } else {
            dprintf(1, "%s: (%u, %u, %u)\n",
                    d->name, d->lcyls, d->lheads, d->lsecs);
        }
        i++;
    } while (f);
}

// Search the bios-geometry list for the given glob pattern.
static BootDeviceLCHS *
boot_lchs_find(const char *glob)
{
    dprintf(1, "Searching bios-geometry for: %s\n", glob);
    int i;
    for (i = 0; i < BiosGeometryCount; i++)
        if (BiosGeometry[i].lcyls && glob_prefix(glob, BiosGeometry[i].name))
            return &BiosGeometry[i];
    return NULL;
}

int boot_lchs_find_pci_device(struct pci_device *pci, struct chs_s *chs)
{
    if (!CONFIG_HOST_BIOS_GEOMETRY)
        return -1;
    char desc[256];
    build_pci_path(desc, sizeof(desc), "*", pci);
    BootDeviceLCHS *b = boot_lchs_find(desc);
    if (!b)
        return -1;
    chs->cylinder = (u16)b->lcyls;
    chs->head = (u16)b->lheads;
    chs->sector = (u16)b->lsecs;
    return 0;
}

int boot_lchs_find_scsi_device(struct pci_device *pci, int target, int lun,
                               struct chs_s *chs)
{
    if (!CONFIG_HOST_BIOS_GEOMETRY)
        return -1;
    if (!pci)
        // support only pci machine for now
        return -1;
    // Find scsi drive - for example: /pci@i0cf8/scsi@5/channel@0/disk@1,0
    char desc[256];
    build_scsi_path(desc, sizeof(desc), pci, target, lun);
    BootDeviceLCHS *b = boot_lchs_find(desc);
    if (!b)
        return -1;
    chs->cylinder = (u16)b->lcyls;
    chs->head = (u16)b->lheads;
    chs->sector = (u16)b->lsecs;
    return 0;
}

int boot_lchs_find_ata_device(struct pci_device *pci, int chanid, int slave,
                              struct chs_s *chs)
{
    if (!CONFIG_HOST_BIOS_GEOMETRY)
        return -1;
    if (!pci)
        // support only pci machine for now
        return -1;
    // Find ata drive - for example: /pci@i0cf8/ide@1,1/drive@1/disk@0
    char desc[256];
    build_ata_path(desc, sizeof(desc), pci, chanid, slave);
    BootDeviceLCHS *b = boot_lchs_find(desc);
    if (!b)
        return -1;
    chs->cylinder = (u16)b->lcyls;
    chs->head = (u16)b->lheads;
    chs->sector = (u16)b->lsecs;
    return 0;
}


/****************************************************************
 * Boot priority ordering
 ****************************************************************/

static char **Bootorder VARVERIFY32INIT;
static int BootorderCount;

static void
loadBootOrder(void)
{
    if (!CONFIG_BOOTORDER)
        return;

    char *f = romfile_loadfile("bootorder", NULL);
    if (!f)
        return;

    int i = 0;
    BootorderCount = 1;
    while (f[i]) {
        if (f[i] == '\n')
            BootorderCount++;
        i++;
    }
    Bootorder = malloc_tmphigh(BootorderCount*sizeof(char*));
    if (!Bootorder) {
        warn_noalloc();
        free(f);
        BootorderCount = 0;
        return;
    }

    dprintf(1, "boot order:\n");
    i = 0;
    do {
        Bootorder[i] = f;
        f = strchr(f, '\n');
        if (f)
            *(f++) = '\0';
        Bootorder[i] = nullTrailingSpace(Bootorder[i]);
        dprintf(1, "%d: %s\n", i+1, Bootorder[i]);
        i++;
    } while (f);
}

// Search the bootorder list for the given glob pattern.
static int
find_prio(const char *glob)
{
    dprintf(1, "Searching bootorder for: %s\n", glob);
    int i;
    for (i = 0; i < BootorderCount; i++)
        if (glob_prefix(glob, Bootorder[i]))
            return i+1;
    return -1;
}

u8 is_bootprio_strict(void)
{
    static int prio_halt = -2;

    if (prio_halt == -2)
        prio_halt = find_prio("HALT");
    return prio_halt >= 0;
}

int bootprio_find_pci_device(struct pci_device *pci)
{
    if (CONFIG_CSM)
        return csm_bootprio_pci(pci);
    if (!CONFIG_BOOTORDER)
        return -1;
    // Find pci device - for example: /pci@i0cf8/ethernet@5
    char desc[256];
    build_pci_path(desc, sizeof(desc), "*", pci);
    return find_prio(desc);
}

int bootprio_find_mmio_device(void *mmio)
{
    if (!CONFIG_BOOTORDER)
        return -1;
    char desc[256];
    snprintf(desc, sizeof(desc), "/virtio-mmio@%016x/*", (u32)mmio);
    return find_prio(desc);
}

int bootprio_find_scsi_device(struct pci_device *pci, int target, int lun)
{
    if (!CONFIG_BOOTORDER)
        return -1;
    if (!pci)
        // support only pci machine for now
        return -1;
    char desc[256];
    build_scsi_path(desc, sizeof(desc), pci, target, lun);
    return find_prio(desc);
}

int bootprio_find_scsi_mmio_device(void *mmio, int target, int lun)
{
    if (!CONFIG_BOOTORDER)
        return -1;
    char desc[256];
    snprintf(desc, sizeof(desc), "/virtio-mmio@%016x/*@0/*@%x,%x",
             (u32)mmio, target, lun);
    return find_prio(desc);
}

int bootprio_find_ata_device(struct pci_device *pci, int chanid, int slave)
{
    if (CONFIG_CSM)
        return csm_bootprio_ata(pci, chanid, slave);
    if (!CONFIG_BOOTORDER)
        return -1;
    if (!pci)
        // support only pci machine for now
        return -1;
    char desc[256];
    build_ata_path(desc, sizeof(desc), pci, chanid, slave);
    return find_prio(desc);
}

int bootprio_find_fdc_device(struct pci_device *pci, int port, int fdid)
{
    if (CONFIG_CSM)
        return csm_bootprio_fdc(pci, port, fdid);
    if (!CONFIG_BOOTORDER)
        return -1;
    if (!pci)
        // support only pci machine for now
        return -1;
    // Find floppy - for example: /pci@i0cf8/isa@1/fdc@03f1/floppy@0
    char desc[256], *p;
    p = build_pci_path(desc, sizeof(desc), "isa", pci);
    snprintf(p, desc+sizeof(desc)-p, "/fdc@%04x/floppy@%x", port, fdid);
    return find_prio(desc);
}

int bootprio_find_pci_rom(struct pci_device *pci, int instance)
{
    if (!CONFIG_BOOTORDER)
        return -1;
    // Find pci rom - for example: /pci@i0cf8/scsi@3:rom2
    char desc[256], *p;
    p = build_pci_path(desc, sizeof(desc), "*", pci);
    if (instance)
        snprintf(p, desc+sizeof(desc)-p, ":rom%x", instance);
    return find_prio(desc);
}

int bootprio_find_named_rom(const char *name, int instance)
{
    if (!CONFIG_BOOTORDER)
        return -1;
    // Find named rom - for example: /rom@genroms/linuxboot.bin
    char desc[256], *p;
    p = desc + snprintf(desc, sizeof(desc), "/rom@%s", name);
    if (instance)
        snprintf(p, desc+sizeof(desc)-p, ":rom%x", instance);
    return find_prio(desc);
}

static int usb_portmap(struct usbdevice_s *usbdev)
{
    if (usbdev->hub->op->portmap)
        return usbdev->hub->op->portmap(usbdev->hub, usbdev->port);
    return usbdev->port + 1;
}

static char *
build_usb_path(char *buf, int max, struct usbhub_s *hub)
{
    if (!hub->usbdev)
        // Root hub - nothing to add.
        return buf;
    char *p = build_usb_path(buf, max, hub->usbdev->hub);
    p += snprintf(p, buf+max-p, "/hub@%x", usb_portmap(hub->usbdev));
    return p;
}

int bootprio_find_usb(struct usbdevice_s *usbdev, int lun)
{
    if (!CONFIG_BOOTORDER)
        return -1;
    // Find usb - examples:
    //   pci:  /pci@i0cf8/usb@1,2/storage@1/channel@0/disk@0,0
    //   mmio: /sysbus-xhci@00000000fe900000/storage@1/channel@0/disk@0,0
    char desc[256], *p;

    if (usbdev->hub->cntl->pci)
        p = build_pci_path(desc, sizeof(desc), "usb", usbdev->hub->cntl->pci);
    else if (usbdev->hub->cntl->mmio)
        p = desc + snprintf(desc, sizeof(desc), "/*@%016x"
                            , (u32)usbdev->hub->cntl->mmio);
    else
        return -1;

    p = build_usb_path(p, desc+sizeof(desc)-p, usbdev->hub);
    snprintf(p, desc+sizeof(desc)-p, "/storage@%x/*@0/*@0,%x"
             , usb_portmap(usbdev), lun);
    int ret = find_prio(desc);
    if (ret >= 0)
        return ret;
    // Try usb-host/redir - for example: /pci@i0cf8/usb@1,2/usb-host@1
    snprintf(p, desc+sizeof(desc)-p, "/usb-*@%x", usb_portmap(usbdev));
    return find_prio(desc);
}


/****************************************************************
 * Boot setup
 ****************************************************************/

static int BootRetryTime;
static int CheckFloppySig = 1;

#define DEFAULT_PRIO           9999

static int DefaultFloppyPrio = 101;
static int DefaultCDPrio     = 102;
static int DefaultHDPrio     = 103;
static int DefaultBEVPrio    = 104;

void
boot_init(void)
{
    if (! CONFIG_BOOT)
        return;

    if (CONFIG_QEMU) {
        // On emulators, get boot order from nvram.
        u8 bootflag1 = rtc_read(CMOS_BIOS_BOOTFLAG1);
        CheckFloppySig = boot_cmos_check_floppy_sig(bootflag1);
        u32 bootorder = (rtc_read(CMOS_BIOS_BOOTFLAG2)
                         | ((bootflag1 & 0xf0) << 4));
        DefaultFloppyPrio = DefaultCDPrio = DefaultHDPrio
            = DefaultBEVPrio = DEFAULT_PRIO;
        int i;
        for (i=101; i<104; i++) {
            u32 val = bootorder & 0x0f;
            bootorder >>= 4;
            switch (val) {
            case 1: DefaultFloppyPrio = i; break;
            case 2: DefaultHDPrio = i;     break;
            case 3: DefaultCDPrio = i;     break;
            case 4: DefaultBEVPrio = i;    break;
            }
        }
    }

    BootRetryTime = romfile_loadint("etc/boot-fail-wait", 60*1000);

    loadBootOrder();
    loadBiosGeometry();
}


/****************************************************************
 * BootList handling
 ****************************************************************/

struct bootentry_s {
    int type;
    union {
        u32 data;
        struct segoff_s vector;
        struct drive_s *drive;
    };
    int priority;
    u16 rom_ax;
    const char *description;
    struct hlist_node node;
};
static struct hlist_head BootList VARVERIFY32INIT;

#define IPL_TYPE_FLOPPY      0x01
#define IPL_TYPE_HARDDISK    0x02
#define IPL_TYPE_CDROM       0x03
#define IPL_TYPE_CBFS        0x20
#define IPL_TYPE_BEV         0x80
#define IPL_TYPE_BCV         0x81
#define IPL_TYPE_HALT        0xf0

static struct bootentry_s *
bootentry_add(int type, int prio, u32 data, const char *desc)
{
    if (! CONFIG_BOOT)
        return NULL;
    struct bootentry_s *be = malloc_tmp(sizeof(*be));
    if (!be) {
        warn_noalloc();
        return NULL;
    }
    be->type = type;
    be->priority = prio;
    be->rom_ax = 0;
    be->data = data;
    be->description = desc ?: "?";
    dprintf(3, "Registering bootable: %s (type:%d prio:%d data:%x)\n"
            , be->description, type, prio, data);

    // Add entry in sorted order.
    struct hlist_node **pprev;
    struct bootentry_s *pos;
    hlist_for_each_entry_pprev(pos, pprev, &BootList, node) {
        if (be->priority < pos->priority)
            break;
        if (be->priority > pos->priority)
            continue;
        if (be->type < pos->type)
            break;
        if (be->type > pos->type)
            continue;
        if (be->type <= IPL_TYPE_CDROM
            && (be->drive->type < pos->drive->type
                || (be->drive->type == pos->drive->type
                    && be->drive->cntl_id < pos->drive->cntl_id)))
            break;
    }
    hlist_add(&be->node, pprev);
    return be;
}

// Return the given priority if it's set - defaultprio otherwise.
static inline int defPrio(int priority, int defaultprio) {
    return (priority < 0) ? defaultprio : priority;
}

// Add a BEV vector for a given pnp compatible option rom.  The BEV of an
// IDE mass-storage rom boots its CD-ROM drives, so it takes the CD place
// in the boot order rather than the network one.
void
boot_add_bev(u16 seg, u16 bev, u16 desc, int prio, int cdrom)
{
    bootentry_add(IPL_TYPE_BEV
                  , defPrio(prio, cdrom ? DefaultCDPrio : DefaultBEVPrio)
                  , SEGOFF(seg, bev).segoff
                  , desc ? MAKE_FLATPTR(seg, desc) : "Unknown");
    if (!cdrom)
        DefaultBEVPrio = DEFAULT_PRIO;
}

// Add a bcv entry for an expansion card harddrive or legacy option rom
void
boot_add_bcv(u16 seg, u16 ip, u16 desc, int prio, u16 ax)
{
    struct bootentry_s *be =
        bootentry_add(IPL_TYPE_BCV, defPrio(prio, DefaultHDPrio)
                      , SEGOFF(seg, ip).segoff
                      , desc ? MAKE_FLATPTR(seg, desc) : "Legacy option rom");
    if (be)
        be->rom_ax = ax;
}

void
boot_add_floppy(struct drive_s *drive, const char *desc, int prio)
{
    bootentry_add(IPL_TYPE_FLOPPY, defPrio(prio, DefaultFloppyPrio)
                  , (u32)drive, desc);
}

void
boot_add_hd(struct drive_s *drive, const char *desc, int prio)
{
    bootentry_add(IPL_TYPE_HARDDISK, defPrio(prio, DefaultHDPrio)
                  , (u32)drive, desc);
}

void
boot_add_cd(struct drive_s *drive, const char *desc, int prio)
{
    // Register the drive without touching removable media.  Only the
    // interactive menu needs a volume label; booting validates it afresh.
    bootentry_add(IPL_TYPE_CDROM, defPrio(prio, DefaultCDPrio)
                  , (u32)drive, desc);
}

// Add a CBFS payload entry
void
boot_add_cbfs(void *data, const char *desc, int prio)
{
    bootentry_add(IPL_TYPE_CBFS, defPrio(prio, DEFAULT_PRIO), (u32)data, desc);
}


/****************************************************************
 * Keyboard calls
 ****************************************************************/

// See if a keystroke is pending in the keyboard buffer.
static int
check_for_keystroke(void)
{
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.flags = F_IF|F_ZF;
    // Firmware hotkeys include F11/F12, unlike standard DOS INT 16h.
    br.ah = 0x11;
    call16_int(0x16, &br);
    return !(br.flags & F_ZF);
}

// Return a keystroke - waiting forever if necessary.
static int
get_raw_keystroke(void)
{
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.flags = F_IF;
    br.ah = 0x10;
    call16_int(0x16, &br);

    // Keep menu navigation and both Enter keys interchangeable.
    if (br.al == 0xe0 && br.ah)
        return br.ax & 0xff00;
    if (br.ax == 0xe00d || br.ax == 0xe00a)
        return 0x1c00 | br.al;
    if (br.ax == 0xe02f)
        return 0x352f;
    return br.ax;
}

// Read a keystroke - waiting up to 'msec' milliseconds.
// returns both scancode and ascii code.
int
get_keystroke_full(int msec)
{
    // A zero timeout is a poll, including when draining the BIOS key queue.
    // Do not halt for a PIT tick just to report that no key is available.
    if (!msec) {
        if (check_for_keystroke())
            return get_raw_keystroke();
        return -1;
    }

    // A missing IRQ0 must not freeze unattended boot.  Use short
    // calibrated timer intervals to avoid overflowing the 32-bit deadline.
    while (msec > 0) {
        int interval = msec > 100 ? 100 : msec;
        u32 end = timer_calc(interval);
        for (;;) {
            if (check_for_keystroke())
                return get_raw_keystroke();
            if (timer_check(end))
                break;
            // Permit IRQs and workers without halting for an IRQ.
            yield();
        }
        msec -= interval;
    }
    return -1;
}

// Read a keystroke - waiting up to 'msec' milliseconds.
// returns scancode only.
int
get_keystroke(int msec)
{
    int keystroke = get_keystroke_full(msec);

    if (keystroke < 0)
        return keystroke;
    return keystroke >> 8;
}

/****************************************************************
 * Boot menu and BCV execution
 ****************************************************************/

#define DEFAULT_BOOTMENU_WAIT 2500

/* Model IDs supplied by the matching QEMU Dell system machines.  A model ID
 * alone must not change the legacy SeaBIOS boot interface; the optional
 * POST UI is enabled separately by the user. */
#define WHP_DELL_MODEL_FILE "opt/org.seabios/whp-dell-model"
#define WHP_DELL_POST_UI_FILE "opt/org.seabios/whp-dell-post-ui"
#define WHP_DELL_F2_SCANCODE 0x3c
#define WHP_DELL_F12_SCANCODE 0x86

/* This is an informational compatibility view, not Dell's proprietary Setup.
 * It cannot write CMOS, bypass passwords, or claim unsupported hardware. */
static int
dell_system_information(u32 model, int menukey)
{
    const char *name;
    const char *eisa_id;
    switch (model) {
    case 1:
        name = "System 425E";
        eisa_id = "DEL0001";
        break;
    case 2:
        name = "System 433E";
        eisa_id = "DEL0002";
        break;
    case 3:
        name = "PowerLine Workstation 433DE";
        eisa_id = "DEL0005";
        break;
    default:
        return 0;
    }

    // Emit the information block in one call: the text and user-visible
    // ordering are unchanged, with less repeated printf call setup.
    printf("\nWHP Dell-style System Information (read-only)\n"
           "Emulated model: Dell %s\n"
           "EISA system-board ID: %s\n"
           "Firmware: SeaBIOS %s\n"
           "RAM below 4 GiB: %u MiB\n"
           "Weitek 4167: %s\n"
           "This is not an original Dell BIOS Setup utility.\n",
           name, eisa_id, VERSION, RamSize / (1024 * 1024),
           romfile_loadint("etc/weitek4167", 0) ? "reported" : "not reported");
    printf("%sESC/Enter: continue boot.\n",
           menukey == WHP_DELL_F12_SCANCODE
           ? "F12: one-time boot menu.  " : "");

    for (;;) {
        int key = get_keystroke_full(1000);
        if (key < 0)
            continue;
        if (key == 0x011b || key == 0x1c0d)
            return 0;
        if (menukey == WHP_DELL_F12_SCANCODE
            && key >> 8 == WHP_DELL_F12_SCANCODE)
            return 1;
    }
}

static const char menuchars[] = {
    '1', '2', '3', '4', '5', '6', '7', '8', '9',
    'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i',
    'j', 'k', 'l', 'm', 'n', 'o', 'p', 'q', 'r',
    's', /* skip t (tpm menu) */
    'u', 'v', 'w', 'x', 'y', 'z'
};

// Bound queue draining even if an option ROM reports phantom keys.
static void
drain_boot_keys(void)
{
    int i;
    for (i = 0; i < 32 && get_keystroke(0) >= 0; i++)
        ;
}

// Show IPL option menu.
void
interactive_bootmenu(void)
{
    if (! CONFIG_BOOTMENU) {
        dprintf(1, "Boot menu: not compiled in\n");
        return;
    }
    int show_boot_menu = romfile_loadint("etc/show-boot-menu", 1);
    if (!show_boot_menu) {
        dprintf(1, "Boot menu: disabled by configuration\n");
        return;
    }

    // skip menu if only one boot device and no TPM
    if (show_boot_menu == 2 && !tpm_can_show_menu()
        && !hlist_empty(&BootList) && !BootList.first->next) {
        dprintf(1, "Only one boot device present. Skip boot menu.\n");
        printf("\n");
        return;
    }

    int menutime = romfile_loadint("etc/boot-menu-wait", DEFAULT_BOOTMENU_WAIT);
    int menukey = romfile_loadint("etc/boot-menu-key", 1);
    u32 dell_model = 0;
    int dell_ui = 0;
    if (CONFIG_WHP_DELL_POST_UI) {
        dell_model = romfile_loadint(WHP_DELL_MODEL_FILE, 0);
        dell_ui = dell_model >= 1 && dell_model <= 3
                  && romfile_loadbool(WHP_DELL_POST_UI_FILE, 0);
    }
    /* Preserve an explicitly configured menu key, even ESC or F2. */
    if (dell_ui && !romfile_find("etc/boot-menu-key"))
        menukey = WHP_DELL_F12_SCANCODE;
    int scan_code;
    dprintf(1, "Boot menu: key=%02x wait=%d ms\n", menukey, menutime);
    if (menutime >= 0) {
        drain_boot_keys();

        char *bootmsg = romfile_loadfile("etc/boot-menu-message", NULL);
        if (bootmsg) {
            printf("%s", bootmsg);
        } else if (menukey >= 0x3b && menukey <= 0x44) {
            // F1 through F10 use contiguous BIOS scan codes.
            printf("\nPress F%d for boot menu.\n\n", menukey - 0x3a);
        } else if (menukey == 0x85 || menukey == 0x86) {
            // F11 and F12 use extended BIOS scan codes.
            printf("\nPress F%d for boot menu.\n\n", menukey - 0x85 + 11);
        } else if (menukey == 1) {
            printf("\nPress ESC for boot menu.\n\n");
        } else {
            // Do not falsely advertise ESC for another configured key.
            printf("\nPress configured key for boot menu.\n\n");
        }
        free(bootmsg);
        if (dell_ui && menukey != WHP_DELL_F2_SCANCODE)
            printf("Press F2 for system information (read-only).\n");

        enable_bootsplash();
        scan_code = get_keystroke(menutime);
        disable_bootsplash();
        if (dell_ui && scan_code == WHP_DELL_F2_SCANCODE
            && menukey != WHP_DELL_F2_SCANCODE) {
            if (dell_system_information(dell_model, menukey))
                scan_code = menukey;
            else
                return;
        }
        if (scan_code != menukey)
            return;
    }

    drain_boot_keys();

    printf("Select boot device:\n\n");
    wait_threads();

    // Show menu items
    int maxmenu = 0;
    struct bootentry_s *pos, *boot = NULL;
    hlist_for_each_entry(pos, &BootList, node) {
        char desc[77];
        if (maxmenu >= ARRAY_SIZE(menuchars)) {
            break;
        }
        const char *description = pos->description;
        char *labelled = NULL;
        // Avoid optical media I/O during unattended POST.  Keep the
        // existing physical-hardware policy: even readiness may be slow.
        if (pos->type == IPL_TYPE_CDROM
            && (GET_GLOBAL(PlatformRunningOn) & PF_QEMU)) {
            char *extra = cdrom_media_info(pos->drive);
            if (extra) {
                labelled = znprintf(MAXDESCSIZE, "%s (%s)", description, extra);
                free(extra);
                if (labelled)
                    description = labelled;
            }
        }
        printf("%c. %s\n", menuchars[maxmenu]
               , strtcpy(desc, description, ARRAY_SIZE(desc)));
        free(labelled);
        maxmenu++;
    }
    if (tpm_can_show_menu()) {
        printf("\nt. TPM Configuration\n");
    }

    // Get key press.  If the menu key is ESC, do not restart boot unless
    // 1.5 seconds have passed.  Otherwise users (trained by years of
    // repeatedly hitting keys to enter the BIOS) will end up hitting ESC
    // multiple times and immediately booting the primary boot device.
    int esc_accepted_time = irqtimer_calc(menukey == 1 ? 1500 : 0);
    for (;;) {
        int keystroke = get_keystroke_full(1000);
        if (keystroke == 0x011b && !irqtimer_check(esc_accepted_time))
            continue;
        if (keystroke < 0) // timeout
            continue;

        scan_code = keystroke >> 8;
        int key_ascii = keystroke & 0xff;
        if (tpm_can_show_menu() && key_ascii == 't') {
            printf("\n");
            tpm_menu();
        }
        if (scan_code == 1) {
            // ESC
            printf("\n");
            return;
        }

        maxmenu = 0;
        hlist_for_each_entry(pos, &BootList, node) {
            if (maxmenu >= ARRAY_SIZE(menuchars))
                break;
            if (key_ascii == menuchars[maxmenu]) {
                boot = pos;
                break;
            }
            maxmenu++;
        }
        if (boot)
            break;
    }
    printf("\n");

    // Find entry and make top priority.
    hlist_del(&boot->node);
    boot->priority = 0;
    hlist_add_head(&boot->node, &BootList);
}

// BEV (Boot Execution Vector) list
struct bev_s {
    int type;
    u32 vector;
};
static struct bev_s BEV[20];
static int BEVCount;
static int HaveHDBoot, HaveFDBoot;

static void
add_bev(int type, u32 vector)
{
    if (type == IPL_TYPE_HARDDISK && HaveHDBoot++)
        return;
    if (type == IPL_TYPE_FLOPPY && HaveFDBoot++)
        return;
    if (BEVCount >= ARRAY_SIZE(BEV))
        return;
    struct bev_s *bev = &BEV[BEVCount++];
    bev->type = type;
    bev->vector = vector;
}

// Prepare for boot - show menu and run bcvs.
void
bcv_prepboot(void)
{
    if (! CONFIG_BOOT)
        return;

    int haltprio = find_prio("HALT");
    if (haltprio >= 0)
        bootentry_add(IPL_TYPE_HALT, haltprio, 0, "HALT");

    // Map drives and populate BEV list
    struct bootentry_s *pos;
    hlist_for_each_entry(pos, &BootList, node) {
        switch (pos->type) {
        case IPL_TYPE_BCV:
            call_bcv(pos->vector.seg, pos->vector.offset, pos->rom_ax);
            add_bev(IPL_TYPE_HARDDISK, 0);
            break;
        case IPL_TYPE_FLOPPY:
            map_floppy_drive(pos->drive);
            add_bev(IPL_TYPE_FLOPPY, 0);
            break;
        case IPL_TYPE_HARDDISK:
            map_hd_drive(pos->drive);
            add_bev(IPL_TYPE_HARDDISK, 0);
            break;
        case IPL_TYPE_CDROM:
            map_cd_drive(pos->drive);
            // NO BREAK
        default:
            add_bev(pos->type, pos->data);
            break;
        }
    }

    // If nothing added a floppy/hd boot - add it manually.
    add_bev(IPL_TYPE_FLOPPY, 0);
    add_bev(IPL_TYPE_HARDDISK, 0);
}


/****************************************************************
 * Boot code (int 18/19)
 ****************************************************************/

// Jump to a bootup entry point.
static void
call_boot_entry(struct segoff_s bootsegip, u8 bootdrv)
{
    dprintf(1, "Booting from %04x:%04x\n", bootsegip.seg, bootsegip.offset);
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.flags = F_IF;
    br.code = bootsegip;
    // Set the magic number in ax and the boot drive in dl.
    br.dl = bootdrv;
    br.ax = 0xaa55;
    farcall16(&br);
}

// Recover an MBR read when legacy geometry is unavailable.  Keep INT 13h
// hooks in the path, and never use EDD for a floppy.
static int
boot_disk_edd(u8 bootdrv, u16 bootseg)
{
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.flags = F_IF | F_CF;
    br.dl = bootdrv;
    br.ah = 0x41;
    br.bx = 0x55aa;
    call16_int(0x13, &br);
    if ((br.flags & F_CF) || br.bx != 0xaa55 || !(br.cx & 1))
        return -1;

    // An unsuccessful CHS transfer can leave stale boot code in memory.
    memset_fl(MAKE_FLATPTR(bootseg, 0), 0, DISK_SECTOR_SIZE);
    struct int13ext_s packet __attribute__((aligned(4))) = {
        .size = sizeof(packet), .count = 1,
        .data = SEGOFF(bootseg, 0), .lba = 0,
    };
    struct segoff_s addr = FLATPTR_TO_SEGOFF(&packet);
    memset(&br, 0, sizeof(br));
    br.flags = F_IF | F_CF;
    br.dl = bootdrv;
    br.ah = 0x42;
    br.ds = addr.seg;
    br.si = addr.offset;
    call16_int(0x13, &br);
    return (br.flags & F_CF) || !packet.count ? -1 : 0;
}

// Boot from a disk (either floppy or harddrive)
static void
boot_disk(u8 bootdrv)
{
    u16 bootseg = 0x07c0;

    // Do not inherit boot code or partition data from a previous attempt.
    struct mbr_s *mbr = (void*)0;
    memset_fl(MAKE_FLATPTR(bootseg, 0), 0, DISK_SECTOR_SIZE);

    // Read sector. Require the INT 13h handler to report success.
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.flags = F_IF | F_CF;
    br.dl = bootdrv;
    br.es = bootseg;
    br.ah = 2;
    br.al = 1;
    br.cl = 1;
    call16_int(0x13, &br);

    if ((br.flags & F_CF)
        && (!(bootdrv & 0x80) || boot_disk_edd(bootdrv, bootseg))) {
        printf("Boot failed: could not read the boot disk\n\n");
        return;
    }

    if (GET_FARVAR(bootseg, mbr->signature) != MBR_SIGNATURE) {
        if (boot_disk_requires_signature(bootdrv, CheckFloppySig)) {
            printf("Boot failed: not a bootable disk\n\n");
            return;
        }
        dprintf(1, "Floppy boot: missing signature accepted by CMOS policy\n");
    }

    tpm_add_bcv(bootdrv, MAKE_FLATPTR(bootseg, 0), DISK_SECTOR_SIZE);

    /* Canonicalize bootseg:bootip */
    u16 bootip = (bootseg & 0x0fff) << 4;
    bootseg &= 0xf000;

    call_boot_entry(SEGOFF(bootseg, bootip), bootdrv);
}

// Boot from a CD-ROM
// Measure and enter a CD boot image using the caller's CS:IP convention.
static void noinline
boot_cdrom_entry(struct segoff_s entry, u8 drive)
{
    tpm_add_cdrom(drive, SEGOFF_TO_FLATPTR(entry), DISK_SECTOR_SIZE);
    call_boot_entry(entry, drive);
}

// Load the default CD image.
static void
boot_cdrom(struct drive_s *drive)
{
    if (! CONFIG_CDROM_BOOT)
        return;
    printf("Booting from DVD/CD...\n");

    int status = cdrom_boot(drive);
    if (status) {
        printf("Boot failed: Could not read from CDROM (code %04x)\n", status);
        return;
    }

    u8 bootdrv = CDEmu.emulated_drive;
    u16 bootseg = CDEmu.load_segment;

    /* Canonicalize bootseg:bootip */
    u16 bootip = (bootseg & 0x0fff) << 4;
    bootseg &= 0xf000;

    boot_cdrom_entry(SEGOFF(bootseg, bootip), bootdrv);
}

// Boot from a CBFS payload
static void
boot_cbfs(struct cbfs_file *file)
{
    if (!CONFIG_COREBOOT_FLASH)
        return;
    printf("Booting from CBFS...\n");
    cbfs_run_payload(file);
}

// Boot from a BEV entry on an optionrom.
static void
boot_rom(u32 vector)
{
    printf("Booting from ROM...\n");
    struct segoff_s so;
    so.segoff = vector;
    call_boot_entry(so, 0);
}

// Unable to find bootable device - warn user and eventually retry.
static void
boot_fail(void)
{
    if (BootRetryTime == (u32)-1)
        printf("No bootable device.\n");
    else
        printf("No bootable device.  Retrying in %d seconds.\n"
               , BootRetryTime/1000);
    // Wait for 'BootRetryTime' milliseconds and then reboot.
    u32 end = irqtimer_calc(BootRetryTime);
    for (;;) {
        if (BootRetryTime != (u32)-1 && irqtimer_check(end))
            break;
        yield_toirq();
    }
    printf("Rebooting.\n");
    reset();
}

int BootSequence VARLOW = -1;

// Attempt one entry from the boot table.
static void
boot_attempt(int seq_nr)
{
    // Boot the given BEV type.
    struct bev_s *ie = &BEV[seq_nr];
    dprintf(1, "Boot attempt %d: IPL type %d\n", seq_nr, ie->type);
    switch (ie->type) {
    case IPL_TYPE_FLOPPY:
        printf("Booting from Floppy...\n");
        boot_disk(0x00);
        break;
    case IPL_TYPE_HARDDISK:
        printf("Booting from Hard Disk...\n");
        boot_disk(0x80);
        break;
    case IPL_TYPE_CDROM:
        boot_cdrom((void*)ie->vector);
        break;
    case IPL_TYPE_CBFS:
        boot_cbfs((void*)ie->vector);
        break;
    case IPL_TYPE_BEV:
        boot_rom(ie->vector);
        break;
    case IPL_TYPE_HALT:
        boot_fail();
        panic("Boot failure recovery returned unexpectedly\n");
    }
}

// Determine next boot method and attempt a boot using it.
static void
do_boot(int seq_nr)
{
    if (! CONFIG_BOOT)
        panic("Boot support not compiled in.\n");

    for (; seq_nr >= 0 && seq_nr < BEVCount; seq_nr++) {
        BootSequence = seq_nr;
        boot_attempt(seq_nr);

        // Respect INT 18h hooks. The built-in handler does not return.
        struct bregs br;
        memset(&br, 0, sizeof(br));
        br.flags = F_IF;
        call16_int(0x18, &br);

        // A returning hook must not return through the discarded stack.
        dprintf(1, "INT 18h returned; continuing boot order\n");
        if (CONFIG_CDROM_BOOT)
            cdemu_terminate();
    }
    boot_fail();
    panic("Boot failure recovery returned unexpectedly\n");
}

// Boot Failure recovery: try the next device.
void VISIBLE32FLAT
handle_18(void)
{
    debug_enter(NULL, DEBUG_HDL_18);
    if (CONFIG_CDROM_BOOT)
        cdemu_terminate();
    int seq = BootSequence + 1;
    BootSequence = seq;
    do_boot(seq);
}

// INT 19h Boot Load Service Entry Point
void VISIBLE32FLAT
handle_19(void)
{
    debug_enter(NULL, DEBUG_HDL_19);
    dprintf(1, "INT 19h: bootstrap entered\n");
    if (CONFIG_CDROM_EMU && CDEmuBootPending) {
        CDEmuBootPending = 0;
        BootSequence = -1;
        u16 seg = CDEmu.load_segment;
        u8 drive = CDEmu.emulated_drive;
        void *dest = MAKE_FLATPTR(seg, 0);
        u16 sectors = CDEmu.sector_count;
        u16 first = sectors > 4 ? 4 : sectors;
        memcpy(dest, bounce_buf_fl, first * DISK_SECTOR_SIZE);
        if (sectors <= first
            || !cdrom_load_image(emulated_drive_gf, CDEmu.ilba + 1,
                                 sectors - first,
                                 dest + CDROM_SECTOR_SIZE, bounce_buf_fl))
            boot_cdrom_entry(SEGOFF(seg, 0), drive);
        else
            printf("Boot failed: Could not read selected CD image\n");
    }
    if (CONFIG_CDROM_BOOT)
        cdemu_terminate();
    BootSequence = 0;
    do_boot(0);
}
