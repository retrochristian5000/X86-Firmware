// 16bit code to access hard drives.
//
// Copyright (C) 2008  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "biosvar.h" // SET_BDA
#include "bregs.h" // struct bregs
#include "byteorder.h" // be32_to_cpu
#include "config.h" // CONFIG_*
#include "hw/ata.h" // ATA_CB_DC
#include "hw/blockcmd.h" // struct cdbres_request_sense
#include "hw/pic.h" // pic_eoi_irq
#include "device-post.h" // bios_device_post
#include "legacy-memory.h" // legacy_buffer_fits
#include "output.h" // debug_enter
#include "stacks.h" // call16_int
#include "std/disk.h" // DISK_RET_SUCCESS
#include "string.h" // memset
#include "util.h" // CDRom_locks
#include "x86.h" // irq_disable


/****************************************************************
 * Return status functions
 ****************************************************************/

static void
__disk_ret(struct bregs *regs, u32 linecode, const char *fname)
{
    u8 code = linecode;
    if (regs->dl < EXTSTART_HD)
        SET_BDA(floppy_last_status, code);
    else
        SET_BDA(disk_last_status, code);
    if (code)
        __set_code_invalid(regs, linecode, fname);
    else
        set_code_success(regs);
}

static void
__disk_ret_unimplemented(struct bregs *regs, u32 linecode, const char *fname)
{
    u8 code = linecode;
    if (regs->dl < EXTSTART_HD)
        SET_BDA(floppy_last_status, code);
    else
        SET_BDA(disk_last_status, code);
    __set_code_unimplemented(regs, linecode, fname);
}

static void
__disk_stub(struct bregs *regs, int lineno, const char *fname)
{
    __warn_unimplemented(regs, lineno, fname);
    __disk_ret(regs, DISK_RET_SUCCESS | (lineno << 8), fname);
}

#define disk_ret(regs, code) \
    __disk_ret((regs), (code) | (__LINE__ << 8), __func__)
#define disk_ret_unimplemented(regs, code) \
    __disk_ret_unimplemented((regs), (code) | (__LINE__ << 8), __func__)
#define DISK_STUB(regs)                         \
    __disk_stub((regs), __LINE__, __func__)


/****************************************************************
 * Helper functions
 ****************************************************************/

// Get the cylinders/heads/sectors for the given drive.
static struct chs_s
getLCHS(struct drive_s *drive_fl)
{
    struct chs_s res = { };
    if (CONFIG_CDROM_EMU && drive_fl == GET_GLOBAL(cdemu_drive_gf)) {
        // Emulated drive - get info from CDEmu.  (It's not possible to
        // populate the geometry directly in the driveid because the
        // geometry is only known after the bios segment is made
        // read-only).
        u8 sptcyl = GET_LOW(CDEmu.chs.sptcyl);
        res.cylinder = GET_LOW(CDEmu.chs.cyllow) + ((sptcyl << 2) & 0x300) + 1;
        res.head = GET_LOW(CDEmu.chs.heads) + 1;
        res.sector = sptcyl & 0x3f;
        return res;
    }
    res.cylinder = GET_FLATPTR(drive_fl->lchs.cylinder);
    res.head = GET_FLATPTR(drive_fl->lchs.head);
    res.sector = GET_FLATPTR(drive_fl->lchs.sector);
    return res;
}

// Execute a "disk_op_s" request after jumping to the extra stack.
static int
__send_disk_op(struct disk_op_s *op_far, u16 op_seg)
{
    struct disk_op_s dop;
    memcpy_far(GET_SEG(SS), &dop, op_seg, op_far, sizeof(dop));

    int status = process_op(&dop);

    // Update count with total sectors transferred.
    SET_FARVAR(op_seg, op_far->count, dop.count);

    return status;
}

// Execute a "disk_op_s" request (using the extra 16bit stack).
static int
send_disk_op(struct disk_op_s *op)
{
    ASSERT16();
    if (! CONFIG_DRIVES)
        return -1;
    if (!CONFIG_ENTRY_EXTRASTACK)
        // Jump on to extra stack
        return stack_hop(__send_disk_op, op, GET_SEG(SS));
    return process_op(op);
}

// Media changes seen on each CD drive, reported once by INT 13h AH=49h.
u8 CDRom_changed[BUILD_MAX_EXTDRIVE] VARLOW;

// After a failed CD command, collect the sense data.  Until it is read, an
// ATAPI device keeps failing commands with UNIT ATTENTION after a disc
// change.  Returns the INT 13h status for the condition, or 0 if none
// applies.
static int noinline
cdrom_sense_status(struct drive_s *drive_fl, u8 extdrive)
{
    struct cdbres_request_sense sense;
    memset(&sense, 0, sizeof(sense));
    struct disk_op_s dop;
    memset(&dop, 0, sizeof(dop));
    dop.drive_fl = drive_fl;
    dop.command = CMD_REQUEST_SENSE;
    dop.count = 1;
    dop.buf_fl = MAKE_FLATPTR(GET_SEG(SS), &sense);
    if (send_disk_op(&dop) || dop.count != 1)
        return 0;
    // MEDIUM REMOVAL PREVENTED (53h/02h): the drive itself holds the disc.
    // QEMU reports it as 53h/00h with NOT READY or ILLEGAL REQUEST; only a
    // hardware error with 53h/00h is a mechanical eject failure.
    if (sense.asc == 0x53
        && (sense.ascq == 0x02 || (sense.flags & 0x0f) != 0x04))
        return DISK_RET_ELOCKED;
    switch (sense.flags & 0x0f) {
    case 0x06:  // UNIT ATTENTION: medium changed or device reset
        SET_LOW(CDRom_changed[extdrive - EXTSTART_CD], 1);
        return DISK_RET_ECHANGED;
    case 0x02:  // NOT READY
        if (sense.asc == 0x3a) {
            SET_LOW(CDRom_changed[extdrive - EXTSTART_CD], 1);
            return DISK_RET_ENOMEDIA;
        }
        return DISK_RET_ENOTREADY;
    default:
        return 0;
    }
}

// Perform read/write/verify using old-style chs accesses
static void noinline
basic_access(struct bregs *regs, struct drive_s *drive_fl, u16 command)
{
    struct disk_op_s dop;
    dop.drive_fl = drive_fl;
    dop.command = command;

    u8 count = regs->al;
    u16 cylinder = regs->ch | ((((u16)regs->cl) << 2) & 0x300);
    u16 sector = regs->cl & 0x3f;
    u16 head = regs->dh;

    if (count > 128 || count == 0 || sector == 0) {
        warn_invalid(regs);
        regs->al = 0;
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    dop.count = count;

    struct chs_s chs = getLCHS(drive_fl);
    u16 nlc=chs.cylinder, nlh=chs.head, nls=chs.sector;

    // sanity check on cyl heads, sec
    if (!nlc || nlc > 1024 || !nlh || nlh > 256 || !nls || nls > 63
        || cylinder >= nlc || head >= nlh || sector > nls) {
        warn_invalid(regs);
        regs->al = 0;
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    // translate lchs to lba
    dop.lba = (((((u32)cylinder * (u32)nlh) + (u32)head) * (u32)nls)
               + (u32)sector - 1);

    // Check the entire request against the BIOS-visible CHS geometry.
    // The first sector can be valid while the last one lies past the disk.
    u64 limit = (u64)nlc * nlh * nls;
    u64 sectors = GET_FLATPTR(drive_fl->sectors);
    if (sectors < limit)
        limit = sectors;
    if (dop.lba >= limit || count > limit - dop.lba) {
        regs->al = 0;
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    dop.buf_fl = MAKE_FLATPTR(regs->es, regs->bx);

    int status = send_disk_op(&dop);

    regs->al = dop.count;

    disk_ret(regs, status);
}

// Perform read/write/verify using new-style "int13ext" accesses.
static void noinline
extended_access(struct bregs *regs, struct drive_s *drive_fl, u16 command)
{
    struct disk_op_s dop;
    struct int13ext_s *param_far = (struct int13ext_s*)(regs->si+0);
    // Validate the supported 16-byte packet prefix before reading fields.
    if (!legacy_buffer_fits(regs->si, sizeof(*param_far))
        || GET_FARVAR(regs->ds, param_far->size) < sizeof(*param_far)
        || GET_FARVAR(regs->ds, param_far->reserved)) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    // EDD 3.0 section 5.3: AL=0 or 1 writes without verify.
    // We do not advertise WRITE VERIFY in AH=48h. Reject AL=2 and
    // reserved values before issuing any write to the device.
    if (command == CMD_WRITE && regs->al > 1) {
        SET_FARVAR(regs->ds, param_far->count, 0);
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    // Get lba and check.
    dop.lba = GET_FARVAR(regs->ds, param_far->lba);
    dop.command = command;
    dop.drive_fl = drive_fl;
    u64 sectors = GET_FLATPTR(drive_fl->sectors);
    dop.count = GET_FARVAR(regs->ds, param_far->count);
    // EDD Table 4: the basic packet supports at most 127 blocks.
    // The upper count byte is reserved; FFh extended counts are unsupported.
    if (dop.count > 127 || dop.lba >= sectors
        || (command != CMD_SEEK && dop.count > sectors - dop.lba)) {
        warn_invalid(regs);
        SET_FARVAR(regs->ds, param_far->count, 0);
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    // Only read and write transfer data to/from the caller's buffer.
    dop.buf_fl = NULL;
    if ((command == CMD_READ || command == CMD_WRITE) && dop.count) {
        struct segoff_s data = GET_FARVAR(regs->ds, param_far->data);
        // AH=41h does not advertise the optional flat-buffer extension.
        if (data.segoff == 0xffffffffu) {
            SET_FARVAR(regs->ds, param_far->count, 0);
            disk_ret(regs, DISK_RET_EPARAM);
            return;
        }
        dop.buf_fl = SEGOFF_TO_FLATPTR(data);
    }
    if (! dop.count) {
        // Nothing to do.
        disk_ret(regs, DISK_RET_SUCCESS);
        return;
    }

    int status = send_disk_op(&dop);

    SET_FARVAR(regs->ds, param_far->count, dop.count);

    // Report media changes and missing media instead of a generic error;
    // reading the sense also lets the next command succeed.
    // A locally rejected optical write sent no packet to the drive.
    // REQUEST SENSE could consume a pending notification and mislabel
    // write protection as a media change.
    if (CDROM_DRIVERS && status && status != DISK_RET_EPARAM
        && status != DISK_RET_EWRITEPROTECT && regs->dl >= EXTSTART_CD) {
        int sense_status = cdrom_sense_status(drive_fl, regs->dl);
        if (sense_status)
            status = sense_status;
    }

    disk_ret(regs, status);
}


/****************************************************************
 * Hard Drive functions
 ****************************************************************/

// disk controller reset
static void
disk_1300(struct bregs *regs, struct drive_s *drive_fl)
{
    struct disk_op_s dop;
    memset(&dop, 0, sizeof(dop));
    dop.drive_fl = drive_fl;
    dop.command = CMD_RESET;
    int status = send_disk_op(&dop);
    disk_ret(regs, status);
}

// read disk status
static void
disk_1301(struct bregs *regs, struct drive_s *drive_fl)
{
    u8 v;
    if (regs->dl < EXTSTART_HD)
        // Floppy
        v = GET_BDA(floppy_last_status);
    else
        v = GET_BDA(disk_last_status);
    regs->ah = v;
    set_cf(regs, v);
    // XXX - clear disk_last_status?
}

// read disk sectors
static void
disk_1302(struct bregs *regs, struct drive_s *drive_fl)
{
    basic_access(regs, drive_fl, CMD_READ);
}

// write disk sectors
static void
disk_1303(struct bregs *regs, struct drive_s *drive_fl)
{
    basic_access(regs, drive_fl, CMD_WRITE);
}

// verify disk sectors
static void
disk_1304(struct bregs *regs, struct drive_s *drive_fl)
{
    basic_access(regs, drive_fl, CMD_VERIFY);
}

// format disk track
static void noinline
disk_1305(struct bregs *regs, struct drive_s *drive_fl)
{
    debug_stub(regs);

    struct chs_s chs = getLCHS(drive_fl);
    u16 nlc=chs.cylinder, nlh=chs.head, nls=chs.sector;

    u8 count = regs->al;
    u8 cylinder = regs->ch;
    u8 head = regs->dh;

    if (cylinder >= nlc || head >= nlh || count == 0 || count > nls) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    struct disk_op_s dop;
    dop.drive_fl = drive_fl;
    dop.command = CMD_FORMAT;
    dop.lba = (((u64)cylinder * (u64)nlh) + (u64)head) * (u64)nls;
    dop.count = count;
    dop.buf_fl = MAKE_FLATPTR(regs->es, regs->bx);
    int status = send_disk_op(&dop);
    disk_ret(regs, status);
}

// Counts must fit the legacy INT 13h CHS register encoding.
static int
legacy_chs_valid(struct chs_s chs)
{
    return chs.cylinder && chs.cylinder <= 1024
        && chs.head && chs.head <= 256 && chs.sector && chs.sector <= 63;
}

// Preserve the historical reserved-cylinder policy for automatic geometry.
static u16
legacy_hd_cylinders(struct drive_s *drive, u16 cylinders)
{
    // El Torito Figure 9 already supplies the exact maximum cylinder.
    if (CONFIG_CDROM_EMU && drive == GET_GLOBAL(cdemu_drive_gf))
        return cylinders;
    // QEMU's explicit logical CHS describes usable cylinders, not raw
    // physical geometry with a diagnostic cylinder.  LILO's linear fallback
    // rejects cylinders above the AH=08h maximum before issuing a read.
    if (GET_FLATPTR(drive->translation) == TRANSLATION_HOST)
        return cylinders;
    return cylinders > 1 ? cylinders - 1 : cylinders;
}

// Count the guest-visible floppy drives, including El Torito emulation.
static u8
floppy_drive_count(void)
{
    u8 count = GET_GLOBAL(FloppyCount);
    if (CONFIG_CDROM_EMU && GET_LOW(CDEmu.media)) {
        if (GET_LOW(CDEmu.emulated_drive) < EXTSTART_HD)
            count++;
        if (count > 2)
            count = 2;
    }
    return count;
}

// read disk drive parameters
static void noinline
disk_1308(struct bregs *regs, struct drive_s *drive_fl)
{
    // Get logical geometry from table
    struct chs_s chs = getLCHS(drive_fl);
    u16 nlc=chs.cylinder, nlh=chs.head, nls=chs.sector;
    // Reject geometry that cannot be represented in legacy CHS registers.
    // Validate counts before converting them to zero-based maxima.
    if (!legacy_chs_valid(chs)) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    nlc--;
    nlh--;
    u8 count;
    if (regs->dl < EXTSTART_HD) {
        // Floppy
        count = floppy_drive_count();

        u8 type;
        if (CONFIG_CDROM_EMU && drive_fl == GET_GLOBAL(cdemu_drive_gf)) {
            // El Torito media 1/2/3 correspond to CMOS types 2/4/5.
            u8 media = GET_LOW(CDEmu.media);
            type = media == 3 ? 5 : media * 2;
        } else {
            type = GET_FLATPTR(drive_fl->floppy_type);
        }
        regs->bx = type;

        // Return the parameter table for this type; unknown virtual
        // drives keep the original 1.44 MB fallback.
        if (!type || type >= FLOPPY_PARAM_TYPES)
            type = 4;
        regs->es = SEG_BIOS;
        regs->di = (u32)&diskette_param_tables[type];
    } else if (regs->dl < EXTSTART_CD) {
        // Hard drive
        count = GET_BDA(hdcount);
        nlc = legacy_hd_cylinders(drive_fl, chs.cylinder) - 1;

        // AMIBIOS 98 returns the fixed disk table for the first two disks.
        if (CONFIG_AMI_BIOS_EXTENSIONS
            && GET_FLATPTR(drive_fl->type) == DTYPE_ATA) {
            struct segoff_s fdpt = { };
            if (drive_fl == getDrive(EXTTYPE_HD, 0))
                fdpt = GET_IVT(0x41);
            else if (drive_fl == getDrive(EXTTYPE_HD, 1))
                fdpt = GET_IVT(0x46);
            regs->es = fdpt.seg;
            regs->di = fdpt.offset;
        }
    } else {
        // Not supported on CDROM
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    regs->al = 0;
    regs->ch = nlc & 0xff;
    regs->cl = ((nlc >> 2) & 0xc0) | (nls & 0x3f);
    regs->dh = nlh;

    disk_ret(regs, DISK_RET_SUCCESS);
    regs->dl = count;
}

// initialize drive parameters
static void
disk_1309(struct bregs *regs, struct drive_s *drive_fl)
{
    DISK_STUB(regs);
}

// seek to specified cylinder
static void
disk_130c(struct bregs *regs, struct drive_s *drive_fl)
{
    DISK_STUB(regs);
}

// alternate disk reset
static void
disk_130d(struct bregs *regs, struct drive_s *drive_fl)
{
    // Alternate hard disk reset must report the actual backend result.
    if (regs->dl < EXTSTART_HD || regs->dl >= EXTSTART_CD) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    disk_1300(regs, drive_fl);
}

// check drive ready
static void
disk_1310(struct bregs *regs, struct drive_s *drive_fl)
{
    // should look at 40:8E also???

    struct disk_op_s dop;
    dop.drive_fl = drive_fl;
    dop.command = CMD_ISREADY;
    dop.count = 0;
    int status = send_disk_op(&dop);
    disk_ret(regs, status);
}

// recalibrate
static void
disk_1311(struct bregs *regs, struct drive_s *drive_fl)
{
    DISK_STUB(regs);
}

// controller internal diagnostic
static void
disk_1314(struct bregs *regs, struct drive_s *drive_fl)
{
    DISK_STUB(regs);
}

// read disk drive size
static void noinline
disk_1315(struct bregs *regs, struct drive_s *drive_fl)
{
    if (regs->dl < EXTSTART_HD || regs->dl >= EXTSTART_CD) {
        disk_ret(regs, DISK_RET_SUCCESS);
        // Only physical floppy drives can report the FDC change line.
        regs->ah = 1;
        if (regs->dl < EXTSTART_HD
            && GET_FLATPTR(drive_fl->type) == DTYPE_FLOPPY
            && floppy_has_changeline(GET_FLATPTR(drive_fl->floppy_type)))
            regs->ah = 2;
        return;
    }
    // Hard drive

    // Get logical geometry from table
    struct chs_s chs = getLCHS(drive_fl);
    u16 nlc=chs.cylinder, nlh=chs.head, nls=chs.sector;

    if (!legacy_chs_valid(chs)) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    // Match the logical capacity advertised by AH=08h.
    u32 lba = (u32)legacy_hd_cylinders(drive_fl, nlc) * (u32)nlh * (u32)nls;
    disk_ret(regs, DISK_RET_SUCCESS);
    regs->cx = lba >> 16;
    regs->dx = lba & 0xffff;
    regs->ah = 3; // hard disk accessible
}

static void
disk_1316(struct bregs *regs, struct drive_s *drive_fl)
{
    if (regs->dl >= EXTSTART_HD) {
        // Hard drive
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    if (GET_FLATPTR(drive_fl->type) != DTYPE_FLOPPY) {
        disk_ret(regs, DISK_RET_ECHANGED);
        return;
    }

    // memset() rather than "= { }": %es was just loaded for GET_FLATPTR.
    struct disk_op_s dop;
    memset(&dop, 0, sizeof(dop));
    dop.drive_fl = drive_fl;
    dop.command = CMD_MEDIACHANGE;
    int status = send_disk_op(&dop);
    disk_ret(regs, status);
}

// IBM/MS installation check
static void
disk_1341(struct bregs *regs, struct drive_s *drive_fl)
{
    // Require the EDD installation-check input signature.
    if (regs->bx != 0x55aa) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    regs->bx = 0xaa55;  // install check
    regs->cx = 0x0007;  // ext disk access and edd, removable supported
    disk_ret(regs, DISK_RET_SUCCESS);
    regs->ah = 0x30;    // EDD 3.0
}

// IBM/MS extended read
static void
disk_1342(struct bregs *regs, struct drive_s *drive_fl)
{
    extended_access(regs, drive_fl, CMD_READ);
}

// IBM/MS extended write
static void
disk_1343(struct bregs *regs, struct drive_s *drive_fl)
{
    extended_access(regs, drive_fl, CMD_WRITE);
}

// IBM/MS verify
static void
disk_1344(struct bregs *regs, struct drive_s *drive_fl)
{
    extended_access(regs, drive_fl, CMD_VERIFY);
}

// Locks for removable devices
u8 CDRom_locks[BUILD_MAX_EXTDRIVE] VARLOW;

// lock
static void
disk_134500(struct bregs *regs, struct drive_s *drive_fl)
{
    int cdid = regs->dl - EXTSTART_CD;
    u8 locks = GET_LOW(CDRom_locks[cdid]);
    if (locks == 0xff) {
        regs->al = 1;
        disk_ret(regs, DISK_RET_ETOOMANYLOCKS);
        return;
    }
    SET_LOW(CDRom_locks[cdid], locks + 1);
    regs->al = 1;
    disk_ret(regs, DISK_RET_SUCCESS);
}

// unlock
static void
disk_134501(struct bregs *regs, struct drive_s *drive_fl)
{
    int cdid = regs->dl - EXTSTART_CD;
    u8 locks = GET_LOW(CDRom_locks[cdid]);
    if (locks == 0x00) {
        regs->al = 0;
        disk_ret(regs, DISK_RET_ENOTLOCKED);
        return;
    }
    locks--;
    SET_LOW(CDRom_locks[cdid], locks);
    regs->al = (locks ? 1 : 0);
    disk_ret(regs, DISK_RET_SUCCESS);
}

// status
static void
disk_134502(struct bregs *regs, struct drive_s *drive_fl)
{
    int cdid = regs->dl - EXTSTART_CD;
    u8 locks = GET_LOW(CDRom_locks[cdid]);
    regs->al = (locks ? 1 : 0);
    disk_ret(regs, DISK_RET_SUCCESS);
}

static void
disk_1345XX(struct bregs *regs, struct drive_s *drive_fl)
{
    disk_ret_unimplemented(regs, DISK_RET_EPARAM);
}

// IBM/MS lock/unlock drive
static void
disk_1345(struct bregs *regs, struct drive_s *drive_fl)
{
    if (regs->dl < EXTSTART_CD) {
        // Always success for HD
        disk_ret(regs, DISK_RET_SUCCESS);
        return;
    }

    switch (regs->al) {
    case 0x00: disk_134500(regs, drive_fl); break;
    case 0x01: disk_134501(regs, drive_fl); break;
    case 0x02: disk_134502(regs, drive_fl); break;
    default:   disk_1345XX(regs, drive_fl); break;
    }
}

// IBM/MS eject media
static void noinline
disk_1346(struct bregs *regs, struct drive_s *drive_fl)
{
    if (regs->al) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    if (regs->dl < EXTSTART_CD) {
        // Volume Not Removable
        disk_ret(regs, DISK_RET_ENOTREMOVABLE);
        return;
    }

    int cdid = regs->dl - EXTSTART_CD;
    u8 locks = GET_LOW(CDRom_locks[cdid]);
    if (locks != 0) {
        disk_ret(regs, DISK_RET_ELOCKED);
        return;
    }

    // Call removable media eject
    struct bregs br;
    memset(&br, 0, sizeof(br));
    br.ah = 0x52;
    br.dl = regs->dl;
    call16_int(0x15, &br);

    if (br.ah || br.flags & F_CF) {
        // EDD 3.0 section 6: preserve the cache/OS "media in use"
        // veto separately from a drive lock. Fail closed for other errors.
        disk_ret(regs, br.ah == DISK_RET_EINUSE
                 ? DISK_RET_EINUSE : DISK_RET_ELOCKED);
        return;
    }
    // The INT 15h hook may have acquired a lock while flushing media.
    if (GET_LOW(CDRom_locks[cdid])) {
        disk_ret(regs, DISK_RET_ELOCKED);
        return;
    }
    if (!CDROM_DRIVERS) {
        disk_ret(regs, DISK_RET_SUCCESS);
        return;
    }

    // Open the tray.  A unit attention still pending from an earlier
    // change fails the first attempt; reading its sense clears it.
    int status = DISK_RET_EEJECTFAILED;
    int tries;
    for (tries = 0; tries < 2; tries++) {
        struct disk_op_s dop;
        memset(&dop, 0, sizeof(dop));
        dop.drive_fl = drive_fl;
        dop.command = CMD_EJECT;
        if (!send_disk_op(&dop)) {
            status = DISK_RET_SUCCESS;
            SET_LOW(CDRom_changed[cdid], 1);
            break;
        }
        int sense_status = cdrom_sense_status(drive_fl, regs->dl);
        if (sense_status == DISK_RET_ELOCKED
            || sense_status == DISK_RET_ENOMEDIA) {
            status = sense_status;
            break;
        }
        // Anything else but a pending unit attention is a failed eject.
        status = DISK_RET_EEJECTFAILED;
        if (sense_status != DISK_RET_ECHANGED)
            break;
    }
    disk_ret(regs, status);
}

// IBM/MS extended seek
static void
disk_1347(struct bregs *regs, struct drive_s *drive_fl)
{
    extended_access(regs, drive_fl, CMD_SEEK);
}

// Report the capacity of the disc in a CD drive.  Without a readable
// disc the generic "maximum values" answer from fill_edd() stands.
static void noinline
cdrom_edd_capacity(struct bregs *regs, struct drive_s *drive_fl)
{
    struct cdbres_read_capacity cap;
    memset(&cap, 0, sizeof(cap));
    struct disk_op_s dop;
    memset(&dop, 0, sizeof(dop));
    dop.drive_fl = drive_fl;
    dop.command = CMD_READ_CAPACITY;
    dop.count = 1;
    dop.buf_fl = MAKE_FLATPTR(GET_SEG(SS), &cap);
    int tries;
    for (tries = 0; ; tries++) {
        dop.count = 1;
        if (!send_disk_op(&dop) && dop.count == 1)
            break;
        // Unit attention can hide an inserted disc's real capacity.
        // Consume it, preserve AH=49h's change latch and retry once.
        int status = cdrom_sense_status(drive_fl, regs->dl);
        if (tries || status != DISK_RET_ECHANGED)
            return;
    }
    u32 last = be32_to_cpu(cap.sectors);
    if (be32_to_cpu(cap.blksize) != GET_FLATPTR(drive_fl->blksize)
        || last == 0xffffffff)
        return;
    struct int13dpt_s *param_far = (void*)(regs->si+0);
    // 0x34 = removable, media change, lockable; capacity is current.
    SET_FARVAR(regs->ds, param_far->infos, 0x34);
    SET_FARVAR(regs->ds, param_far->sector_count, (u64)last + 1);
}

// IBM/MS get drive parameters
static void
disk_1348(struct bregs *regs, struct drive_s *drive_fl)
{
    int ret = fill_edd(SEGOFF(regs->ds, regs->si), drive_fl);
    if (CDROM_DRIVERS && ret == DISK_RET_SUCCESS && regs->dl >= EXTSTART_CD)
        cdrom_edd_capacity(regs, drive_fl);
    disk_ret(regs, ret);
}

// IBM/MS extended media change
static void
disk_1349(struct bregs *regs, struct drive_s *drive_fl)
{
    if (regs->dl < EXTSTART_CD) {
        // Always success for HD
        disk_ret(regs, DISK_RET_SUCCESS);
        return;
    }
    if (!CDROM_DRIVERS) {
        // No CD driver is configured, so no CD drive can be present.
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    // Report a change seen since the last call, or ask the drive now.
    u8 cdid = regs->dl - EXTSTART_CD;
    int changed = GET_LOW(CDRom_changed[cdid]);
    if (!changed) {
        struct disk_op_s dop;
        memset(&dop, 0, sizeof(dop));
        dop.drive_fl = drive_fl;
        dop.command = CMD_TEST_UNIT_READY;
        if (send_disk_op(&dop)) {
            int sense_status = cdrom_sense_status(drive_fl, regs->dl);
            changed = sense_status == DISK_RET_ECHANGED
                || sense_status == DISK_RET_ENOMEDIA;
        }
    }
    SET_LOW(CDRom_changed[cdid], 0);
    disk_ret(regs, changed ? DISK_RET_ECHANGED : DISK_RET_SUCCESS);
}

// IBM/MS set hardware configuration (Phoenix EDD 3.0 section 5.10).
static void
disk_134e(struct bregs *regs, struct drive_s *drive_fl)
{
    if (regs->dl >= EXTSTART_CD) {
        // Legacy ATA packet commands always use PIO, so disabling BIOS
        // DMA is already satisfied and does not affect another device.
        // Neither PIO timing nor prefetch is configured by this service.
        if (regs->al == 0x06
            && GET_FLATPTR(drive_fl->type) == DTYPE_ATA_ATAPI) {
            regs->al = 0;
            disk_ret(regs, DISK_RET_SUCCESS);
        } else {
            disk_ret(regs, DISK_RET_EPARAM);
        }
        return;
    }

    // Preserve existing fixed-disk behavior.
    switch (regs->al) {
    case 0x01:
    case 0x03:
    case 0x04:
    case 0x06:
        disk_ret(regs, DISK_RET_SUCCESS);
        break;
    default:
        disk_ret(regs, DISK_RET_EPARAM);
        break;
    }
}

static void
disk_13XX(struct bregs *regs, struct drive_s *drive_fl)
{
    disk_ret_unimplemented(regs, DISK_RET_EPARAM);
}

static void
disk_13(struct bregs *regs, struct drive_s *drive_fl)
{
    //debug_stub(regs);

    // clear completion flag
    SET_BDA(disk_interrupt_flag, 0);

    switch (regs->ah) {
    case 0x00: disk_1300(regs, drive_fl); break;
    case 0x01: disk_1301(regs, drive_fl); break;
    case 0x02: disk_1302(regs, drive_fl); break;
    case 0x03: disk_1303(regs, drive_fl); break;
    case 0x04: disk_1304(regs, drive_fl); break;
    case 0x05: disk_1305(regs, drive_fl); break;
    case 0x08: disk_1308(regs, drive_fl); break;
    case 0x09: disk_1309(regs, drive_fl); break;
    case 0x0c: disk_130c(regs, drive_fl); break;
    case 0x0d: disk_130d(regs, drive_fl); break;
    case 0x10: disk_1310(regs, drive_fl); break;
    case 0x11: disk_1311(regs, drive_fl); break;
    case 0x14: disk_1314(regs, drive_fl); break;
    case 0x15: disk_1315(regs, drive_fl); break;
    case 0x16: disk_1316(regs, drive_fl); break;
    case 0x41: disk_1341(regs, drive_fl); break;
    case 0x42: disk_1342(regs, drive_fl); break;
    case 0x43: disk_1343(regs, drive_fl); break;
    case 0x44: disk_1344(regs, drive_fl); break;
    case 0x45: disk_1345(regs, drive_fl); break;
    case 0x46: disk_1346(regs, drive_fl); break;
    case 0x47: disk_1347(regs, drive_fl); break;
    case 0x48: disk_1348(regs, drive_fl); break;
    case 0x49: disk_1349(regs, drive_fl); break;
    case 0x4e: disk_134e(regs, drive_fl); break;
    default:   disk_13XX(regs, drive_fl); break;
    }
}

static void
floppy_13(struct bregs *regs, struct drive_s *drive_fl)
{
    // Only limited commands are supported on floppies.
    switch (regs->ah) {
    case 0x00:
    case 0x01:
    case 0x02:
    case 0x03:
    case 0x04:
    case 0x05:
    case 0x08:
    case 0x15:
    case 0x16:
        disk_13(regs, drive_fl);
        break;
    default:   disk_13XX(regs, drive_fl); break;
    }
}

// Restore the original drive numbering before trying another boot device.
void
cdemu_terminate(void)
{
    u8 media = GET_LOW(CDEmu.media);
    if (media == 4) {
        u8 count = GET_BDA(hdcount);
        if (count)
            SET_BDA(hdcount, count - 1);
    } else if (media) {
        set_equipment_flags(0xc1, GET_LOW(CDEmuSavedEquipment));
    }
    SET_LOW(CDEmu.media, 0);
    SET_LOW(CDEmu.emulated_drive, 0xff);
    SET_LOW(emulated_drive_gf, NULL);
    SET_LOW(CDEmuBootPending, 0);
}

// ElTorito - Terminate disk emu
static void
cdemu_134b(struct bregs *regs)
{
    if (regs->al > 1 || !legacy_buffer_fits(regs->si, sizeof(CDEmu))) {
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    // El Torito 1.0 section 6.2: DL selects the recorded boot drive or
    // 7Fh for all drives. Media zero is valid only for an active optical
    // boot record, not an uninitialized/terminated packet.
    u8 drive = GET_LOW(CDEmu.emulated_drive);
    if (drive == 0xff || (regs->dl != 0x7f && regs->dl != drive)) {
        // Darwin boot-122 also inspects this byte when CF is set.
        // Do not let a zero-filled caller buffer identify floppy A: as CD.
        struct eltorito_s *param_far = (void*)(regs->si+0);
        SET_FARVAR(regs->ds, param_far->emulated_drive, 0xff);
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }
    memcpy_far(regs->ds, (void*)(regs->si+0), SEG_LOW, &CDEmu, sizeof(CDEmu));

    // Return the old status packet before restoring normal drive numbering.
    if (regs->al == 0x00)
        cdemu_terminate();

    disk_ret(regs, DISK_RET_SUCCESS);
}


// Common El Torito transfer checks and complete optical reads.
static int noinline
cdemu_buffer_fits(u32 start, u32 bytes, u8 *bounce)
{
    u32 limit = (u32)GET_BDA(mem_size_kb) * 1024;
    u32 end = start + bytes;
    return start < limit && bytes <= limit - start
        && end <= BUILD_LOWRAM_END
        && (end <= (u32)bounce || start >= (u32)bounce + CDROM_SECTOR_SIZE);
}

static int noinline
cdemu_read_blocks(struct drive_s *drive, u32 lba, u16 count, void *buf)
{
    struct disk_op_s dop;
    dop.drive_fl = drive;
    dop.command = CMD_READ;
    dop.lba = lba;
    dop.count = count;
    dop.buf_fl = buf;
    int status = send_disk_op(&dop);
    if (status)
        return status;
    return dop.count == count ? DISK_RET_SUCCESS : DISK_RET_ECONTROLLER;
}

// Select the physical ATAPI CD drive from Figure 9's controller tuple.
static struct drive_s *noinline
cdemu_find_atapi(const struct eltorito_s *spec, u8 *cdid)
{
    int i;
    for (i = 0; i < BUILD_MAX_EXTDRIVE; i++) {
        struct drive_s *candidate = getDrive(EXTTYPE_CD, i);
        if (!candidate || GET_FLATPTR(candidate->type) != DTYPE_ATA_ATAPI)
            continue;
        u32 id = GET_FLATPTR(candidate->cntl_id);
        if (id / 2 == spec->controller_index && id % 2 == spec->device_spec) {
            *cdid = EXTSTART_CD + i;
            return candidate;
        }
    }
    return NULL;
}

static void
cdemu_floppy_geometry(struct eltorito_s *spec)
{
    spec->chs.cyllow = 79;
    spec->chs.heads = 1;
    spec->chs.sptcyl = spec->media == 1 ? 15 : spec->media == 2 ? 18 : 36;
}

// Publish the mapping only after validation and a complete optical read.
static void noinline
cdemu_install(struct eltorito_s *spec, struct drive_s *drive)
{
    cdemu_terminate();
    if (spec->media && spec->media < 4) {
        cdemu_floppy_geometry(spec);
        SET_LOW(CDEmuSavedEquipment, GET_BDA(equipment_list_flags) & 0xc1);
        set_equipment_flags(0xc1, GET_GLOBAL(FloppyCount) ? 0x41 : 0x01);
    } else if (spec->media == 4) {
        SET_BDA(hdcount, GET_BDA(hdcount) + 1);
    }
    // The firmware uses its own cache rather than the optional user buffer.
    spec->buffer_segment = 0;
    memcpy_far(SEG_LOW, &CDEmu, GET_SEG(SS), spec, sizeof(*spec));
    SET_LOW(emulated_drive_gf, drive);
}

// El Torito 4Ah: initiate disk emulation and return to the current caller.
static void
cdemu_134a(struct bregs *regs)
{
    struct eltorito_s spec;
    if (regs->al || !legacy_buffer_fits(regs->si, sizeof(spec)))
        goto invalid;
    memcpy_far(GET_SEG(SS), &spec, regs->ds, (void*)(regs->si+0),
               sizeof(spec));

    // This implementation supports floppy A: and hard-disk C: on ATAPI.
    if (spec.size != sizeof(spec) || !spec.media || spec.media > 4
        || !spec.ilba || spec.device_spec > 1 || !GET_GLOBAL(cdemu_drive_gf)
        || spec.emulated_drive != (spec.media == 4 ? EXTSTART_HD : 0))
        goto invalid;

    u8 cdid;
    struct drive_s *drive = cdemu_find_atapi(&spec, &cdid);
    if (!drive || !GET_GLOBAL(bounce_buf_fl))
        goto invalid;
    if (spec.media == 4) {
        if (!(spec.chs.sptcyl & 0x3f)
            || (GET_BDA(hdcount) >= EXTSTART_CD - EXTSTART_HD
                && GET_LOW(CDEmu.media) != 4))
            goto invalid;
    } else {
        cdemu_floppy_geometry(&spec);
    }

    // Probe the last optical block covered by the virtual geometry.
    // CDs often have an unknown drive->sectors value until media is read.
    u32 cylinders = spec.chs.cyllow + ((spec.chs.sptcyl << 2) & 0x300) + 1;
    u32 sectors = cylinders * (spec.chs.heads + 1) * (spec.chs.sptcyl & 0x3f);
    u32 last = (sectors - 1) / 4;
    if (last > 0xffffffffU - spec.ilba)
        goto invalid;
    int status = cdemu_read_blocks(drive, spec.ilba + last, 1,
                                   GET_GLOBAL(bounce_buf_fl));
    if (status) {
        disk_ret(regs, status);
        return;
    }

    // Figure 9's load address and load count apply only to 4Ch.
    // 4Ah never writes to the guest's boot image buffer or calls INT 19h.
    spec.load_segment = 0;
    spec.sector_count = 0;
    cdemu_install(&spec, drive);
    SET_LOW(CDEmuBootPending, 0);
    disk_ret(regs, DISK_RET_SUCCESS);
    return;
invalid:
    disk_ret(regs, DISK_RET_EPARAM);
}

// El Torito 4Ch: stage one optical block before abandoning the caller.
static void
cdemu_134c(struct bregs *regs)
{
    struct eltorito_s spec;
    if (!CONFIG_CDROM_BOOT || regs->al
        || !legacy_buffer_fits(regs->si, sizeof(spec)))
        goto invalid;
    memcpy_far(GET_SEG(SS), &spec, regs->ds, (void*)(regs->si+0),
               sizeof(spec));

    // Stage the initial block before abandoning the caller. INT 19h loads
    // remaining blocks on a fresh stack, not over the active caller.
    if (spec.size != sizeof(spec) || spec.media > 4 || !spec.ilba
        || !spec.sector_count || spec.device_spec > 1
        || (spec.sector_count - 1U) / 4 > 0xffffffffU - spec.ilba)
        goto invalid;
    if (spec.media && !GET_GLOBAL(cdemu_drive_gf))
        goto invalid;

    u8 cdid;
    struct drive_s *drive = cdemu_find_atapi(&spec, &cdid);
    if (!drive)
        goto invalid;

    u8 bootdrv = spec.media == 0 ? cdid
        : spec.media == 4 ? EXTSTART_HD : 0;
    if (spec.emulated_drive != bootdrv)
        goto invalid;
    if (spec.media == 4 && !(spec.chs.sptcyl & 0x3f))
        goto invalid;

    if (!spec.load_segment)
        spec.load_segment = 0x07c0;
    u32 start = (u32)spec.load_segment << 4;
    u8 *bounce = GET_GLOBAL(bounce_buf_fl);
    if (!bounce || start < 0x7c00
        || !cdemu_buffer_fits(start, (u32)spec.sector_count * DISK_SECTOR_SIZE,
                              bounce))
        goto invalid;

    if (spec.media == 4 && GET_BDA(hdcount) >= EXTSTART_CD - EXTSTART_HD
        && GET_LOW(CDEmu.media) != 4)
        goto invalid;

    int status = cdemu_read_blocks(drive, spec.ilba, 1, bounce);
    if (status) {
        disk_ret(regs, status);
        return;
    }

    cdemu_install(&spec, drive);
    SET_LOW(CDEmuBootPending, 1);

    // INT 19's internal entry resets the stack; do not return on success.
    irq_disable();
    extern void entry_19(void) __noreturn;
    entry_19();

invalid:
    disk_ret(regs, DISK_RET_EPARAM);
}

/****************************************************************
 * Entry points
 ****************************************************************/

// IBM PS/2 and PC BIOS Interface (1987), pp. 2-54 and 2-67:
// absent disk queries report type zero, not a failed I/O request.
static void
disk_missing(struct bregs *regs)
{
    if (regs->ah == 0x15 && regs->dl < EXTSTART_CD) {
        disk_ret(regs, DISK_RET_SUCCESS);
        if (regs->dl >= EXTSTART_HD)
            regs->cx = regs->dx = 0;
        return;
    }
    if (regs->ah == 0x08 && regs->dl < EXTSTART_HD) {
        regs->ax = regs->bx = regs->cx = regs->es = regs->di = 0;
        regs->dx = floppy_drive_count();
        disk_ret(regs, DISK_RET_SUCCESS);
        return;
    }
    disk_ret(regs, DISK_RET_EPARAM);
}

static void
handle_legacy_disk(struct bregs *regs, u8 extdrive)
{
    if (! CONFIG_DRIVES) {
        // XXX - support handle_1301 anyway?
        disk_ret(regs, DISK_RET_EPARAM);
        return;
    }

    if (extdrive < EXTSTART_HD) {
        struct drive_s *drive_fl = getDrive(EXTTYPE_FLOPPY, extdrive);
        if (!drive_fl)
            goto fail;
        floppy_13(regs, drive_fl);
        return;
    }

    struct drive_s *drive_fl;
    if (extdrive >= EXTSTART_CD)
        drive_fl = getDrive(EXTTYPE_CD, extdrive - EXTSTART_CD);
    else
        drive_fl = getDrive(EXTTYPE_HD, extdrive - EXTSTART_HD);
    if (!drive_fl)
        goto fail;
    disk_13(regs, drive_fl);
    return;

fail:
    disk_missing(regs);
}

void VISIBLE16
handle_40(struct bregs *regs)
{
    debug_enter(regs, DEBUG_HDL_40);
    handle_legacy_disk(regs, regs->dl);
}

// El Torito 4Dh returns optical blocks, even for a 512-byte emulated disk.
static const char catalog_signature[] VAR16 = "CD001\001EL TORITO SPECIFICATION";

static void
cdemu_134d(struct bregs *regs)
{
    struct eltorito_command_s packet;
    if (regs->al || !legacy_buffer_fits(regs->si, sizeof(packet)))
        goto invalid;
    memcpy_far(GET_SEG(SS), &packet, regs->ds, (void*)(regs->si+0),
               sizeof(packet));

    // Keep each request within the disk layer's 64 KiB transfer limit.
    u32 bytes = (u32)packet.count * CDROM_SECTOR_SIZE;
    if (packet.size != sizeof(packet) || !packet.count
        || !legacy_buffer_fits(packet.data.offset, bytes))
        goto invalid;
    u32 dest = (u32)SEGOFF_TO_FLATPTR(packet.data);
    u8 *bounce = GET_GLOBAL(bounce_buf_fl);
    if (!bounce) {
        disk_ret(regs, DISK_RET_ENOTREADY);
        return;
    }
    if (dest < 0x500 || !cdemu_buffer_fits(dest, bytes, bounce))
        goto invalid;

    struct drive_s *drive = NULL;
    if (regs->dl >= EXTSTART_CD)
        drive = getDrive(EXTTYPE_CD, regs->dl - EXTSTART_CD);
    else if (GET_LOW(CDEmu.media) && regs->dl == GET_LOW(CDEmu.emulated_drive))
        drive = GET_LOW(emulated_drive_gf);
    if (!drive || GET_FLATPTR(drive->blksize) != CDROM_SECTOR_SIZE)
        goto invalid;

    // Re-read the descriptor for each call; media may have changed.
    int status = cdemu_read_blocks(drive, 0x11, 1, bounce);
    if (status)
        goto io_error;
    if (GET_FLATPTR(bounce[0]))
        goto invalid;
    unsigned int i;
    for (i = 0; i < sizeof(catalog_signature); i++)
        if (GET_FLATPTR(bounce[i+1]) != GET_GLOBAL(catalog_signature[i]))
            goto invalid;

    u32 base = 0;
    for (i = 0; i < 4; i++)
        base |= (u32)GET_FLATPTR(bounce[0x47+i]) << (8*i);
    u64 lba = (u64)base + packet.start;
    u64 sectors = GET_FLATPTR(drive->sectors);
    if (!base || lba + packet.count > 0x100000000ULL
        || lba >= sectors || packet.count > sectors - lba)
        goto invalid;

    status = cdemu_read_blocks(drive, lba, packet.count, (void*)dest);
    if (status)
        goto io_error;
    disk_ret(regs, DISK_RET_SUCCESS);
    return;

io_error:
    disk_ret(regs, status);
    return;
invalid:
    disk_ret(regs, DISK_RET_EPARAM);
}

// IBM PC/PS2 BIOS Interface, pp. 2-49 and 2-63: AH=00h on
// a fixed disk resets the diskette controller first.  Return the fixed
// disk's own result in AH/CF; keep floppy status separately at 40:41.
static void
reset_floppy_for_fixed_disk(struct bregs *regs)
{
    if (!CONFIG_DRIVES || !CONFIG_FLOPPY || regs->ah != 0
        || regs->dl < EXTSTART_HD || regs->dl >= EXTSTART_CD)
        return;
    u8 i;
    for (i = 0; i < GET_GLOBAL(FloppyCount); i++) {
        struct drive_s *drive = getDrive(EXTTYPE_FLOPPY, i);
        if (!drive || GET_FLATPTR(drive->type) != DTYPE_FLOPPY)
            continue;
        struct disk_op_s dop;
        memset(&dop, 0, sizeof(dop));
        dop.drive_fl = drive;
        dop.command = CMD_RESET;
        int status = send_disk_op(&dop);
        SET_BDA(floppy_last_status, status);
        // One physical controller serves both diskette drives.
        break;
    }
}

// INT 13h Fixed Disk Services Entry Point
void VISIBLE16
handle_13(struct bregs *regs)
{
    debug_enter(regs, DEBUG_HDL_13);
    u8 extdrive = regs->dl;

    reset_floppy_for_fixed_disk(regs);
    if (CONFIG_CDROM_BOOT && regs->ah == 0x4b) {
        cdemu_134b(regs);
        return;
    }
    if (CONFIG_CDROM_EMU) {
        if (regs->ah == 0x4a) {
            cdemu_134a(regs);
            return;
        }
        if (regs->ah == 0x4c) {
            cdemu_134c(regs);
            return;
        }
        if (regs->ah == 0x4d) {
            cdemu_134d(regs);
            return;
        }
        if (GET_LOW(CDEmu.media)) {
            u8 emudrive = GET_LOW(CDEmu.emulated_drive);
            if (extdrive == emudrive) {
                // Access to an emulated drive.
                struct drive_s *cdemu_gf = GET_GLOBAL(cdemu_drive_gf);
                if (regs->ah > 0x16) {
                    // Only old-style commands supported.
                    disk_13XX(regs, cdemu_gf);
                    return;
                }
                disk_13(regs, cdemu_gf);
                return;
            }
            // El Torito floppy emulation exposes only A: and B:.
            // The original A: becomes B:; the original B: is hidden.
            if (emudrive < EXTSTART_HD && extdrive < EXTSTART_HD
                && extdrive > 1) {
                disk_missing(regs);
                return;
            }
            if (extdrive < EXTSTART_CD && ((emudrive ^ extdrive) & 0x80) == 0)
                // Adjust id to make room for emulated drive.
                extdrive--;
        }
    }
    handle_legacy_disk(regs, extdrive);
}

// record completion in BIOS task complete flag
void VISIBLE16
handle_76(void)
{
    debug_isr(DEBUG_ISR_76);
    SET_BDA(disk_interrupt_flag, 0xff);
    bios_device_post(BIOS_POST_DISK);
    // A DOS hook may chain to INT 76h without an IRQ14 in service.
    // Do not acknowledge a different slave interrupt (e.g. ATAPI IRQ15).
    if (CONFIG_HARDWARE_IRQ) {
        outb(0x0b, PORT_PIC2_CMD);
        u8 isr = inb(PORT_PIC2_CMD);
        outb(0x0a, PORT_PIC2_CMD);
        if (isr & 0x40)
            pic_eoi_irq(14);
    }
}
