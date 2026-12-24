// Support for booting from cdroms (the "El Torito" spec).
//
// Copyright (C) 2008,2009  Kevin O'Connor <kevin@koconnor.net>
// Copyright (C) 2002  MandrakeSoft S.A.
//
// This file may be distributed under the terms of the GNU LGPLv3 license.

#include "biosvar.h" // GET_GLOBAL
#include "block.h" // struct drive_s
#include "cdrom-boot-range.h" // cdrom_boot_range_valid
#include "bregs.h" // struct bregs
#include "hw/ata.h" // ATA_CMD_REQUEST_SENSE
#include "hw/blockcmd.h" // CDB_CMD_REQUEST_SENSE
#include "malloc.h" // free
#include "output.h" // dprintf
#include "std/disk.h" // DISK_RET_SUCCESS
#include "string.h" // memset
#include "util.h" // cdrom_prepboot
#include "tcgbios.h" // tpm_*


/****************************************************************
 * CD emulation
 ****************************************************************/

// FFh is outside the allocated BIOS CD drive range. An inactive packet
// must not resemble a no-emulation boot from floppy A: (DL=00h).
struct eltorito_s CDEmu VARLOW = {
    .size = sizeof(CDEmu), .emulated_drive = 0xff,
};
u16 CDEmuSavedEquipment VARLOW;
u8 CDEmuBootPending VARLOW;
struct drive_s *emulated_drive_gf VARLOW;
struct drive_s *cdemu_drive_gf VARFSEG;

static int
cdemu_read(struct disk_op_s *op)
{
    struct drive_s *drive_gf = GET_LOW(emulated_drive_gf);
    struct disk_op_s dop;
    dop.drive_fl = drive_gf;
    dop.command = op->command;
    dop.lba = GET_LOW(CDEmu.ilba) + op->lba / 4;

    int count = op->count;
    op->count = 0;
    if (!count)
        return DISK_RET_SUCCESS;
    u8 *cdbuf_fl = GET_GLOBAL(bounce_buf_fl);
    u8 *buf_fl = op->buf_fl;

    if (!drive_gf || (((op->lba | count) & 3) && !cdbuf_fl))
        return DISK_RET_ENOTREADY;

    if (op->lba & 3) {
        // Partial read of first block.
        dop.count = 1;
        dop.buf_fl = cdbuf_fl;
        int ret = process_op(&dop);
        if (ret || dop.count != 1)
            return ret ?: DISK_RET_ECONTROLLER;
        int thiscount = 4 - (op->lba & 3);
        if (thiscount > count)
            thiscount = count;
        count -= thiscount;
        memcpy_fl(buf_fl, cdbuf_fl + (op->lba & 3) * DISK_SECTOR_SIZE,
                  thiscount * DISK_SECTOR_SIZE);
        buf_fl += thiscount * DISK_SECTOR_SIZE;
        op->count += thiscount;
        dop.lba++;
    }

    if (count > 3) {
        // Read complete optical blocks directly into the caller's buffer.
        int blocks = count / 4;
        dop.count = blocks;
        dop.buf_fl = buf_fl;
        int ret = process_op(&dop);
        if (dop.count > blocks)
            return DISK_RET_ECONTROLLER;
        op->count += dop.count * 4;
        if (ret || dop.count != blocks)
            return ret ?: DISK_RET_ECONTROLLER;
        int thiscount = blocks * 4;
        count -= thiscount;
        buf_fl += thiscount * DISK_SECTOR_SIZE;
        dop.lba += blocks;
    }

    if (count) {
        // Partial read of last block.
        dop.count = 1;
        dop.buf_fl = cdbuf_fl;
        int ret = process_op(&dop);
        if (ret || dop.count != 1)
            return ret ?: DISK_RET_ECONTROLLER;
        memcpy_fl(buf_fl, cdbuf_fl, count * DISK_SECTOR_SIZE);
        op->count += count;
    }

    return DISK_RET_SUCCESS;
}

int
cdemu_process_op(struct disk_op_s *op)
{
    if (!CONFIG_CDROM_EMU)
        return 0;

    switch (op->command) {
    case CMD_READ:
        return cdemu_read(op);
    case CMD_WRITE:
    case CMD_FORMAT:
        return DISK_RET_EWRITEPROTECT;
    default:
        return default_process_op(op);
    }
}

void
cdrom_prepboot(void)
{
    if (!CONFIG_CDROM_EMU)
        return;
    if (!CDCount)
        return;
    if (create_bounce_buf() < 0)
        return;

    struct drive_s *drive = malloc_fseg(sizeof(*drive));
    if (!drive) {
        warn_noalloc();
        return;
    }
    cdemu_drive_gf = drive;
    memset(drive, 0, sizeof(*drive));
    drive->type = DTYPE_CDEMU;
    drive->blksize = DISK_SECTOR_SIZE;
    drive->sectors = (u64)-1;
}


/****************************************************************
 * CD booting
 ****************************************************************/

// El Torito Figure 3: the load count uses 512-byte virtual sectors.
int
cdrom_load_image(struct drive_s *drive, u32 lba, u16 sectors,
                 void *dest, u8 *scratch)
{
    struct disk_op_s dop = { .drive_fl = drive, .command = CMD_READ,
                             .lba = lba, .buf_fl = dest };
    // El Torito addresses are 32-bit optical sectors, not virtual sectors.
    // Refuse an image crossing the addressable range before the first read.
    u32 blocks = (sectors + 3U) / 4;
    if (blocks && (blocks - 1 > 0xffffffffU - lba
                   || (u64)lba + blocks > drive->sectors))
        return -1;
    unsigned tail = sectors % 4;
    sectors /= 4;
    while (sectors) {
        int count = sectors;
        if (count > 64*1024/CDROM_SECTOR_SIZE)
            count = 64*1024/CDROM_SECTOR_SIZE;
        dop.count = count;
        int ret = process_op(&dop);
        if (ret || dop.count != count)
            return -1;
        sectors -= count;
        dop.lba += count;
        dop.buf_fl += count*CDROM_SECTOR_SIZE;
    }
    if (tail) {
        dest = dop.buf_fl;
        dop.buf_fl = scratch;
        dop.count = 1;
        int ret = process_op(&dop);
        if (ret || dop.count != 1)
            return -1;
        memcpy(dest, scratch, tail * (CDROM_SECTOR_SIZE / 4));
    }
    return 0;
}

int
cdrom_boot(struct drive_s *drive)
{
    ASSERT32FLAT();
    struct disk_op_s dop;
    int cdid = getDriveId(EXTTYPE_CD, drive);
    memset(&dop, 0, sizeof(dop));
    dop.drive_fl = drive;
    if (!dop.drive_fl || cdid < 0)
        return 1;

    int ret = scsi_is_ready(&dop);
    if (ret)
        dprintf(5, "scsi_is_ready returned %d\n", ret);

    // Read the Boot Record Volume Descriptor
    u8 buffer[CDROM_SECTOR_SIZE];
    dop.command = CMD_READ;
    dop.lba = 0x11;
    dop.count = 1;
    dop.buf_fl = buffer;
    ret = process_op(&dop);
    if (ret || dop.count != 1)
        return 3;

    // Validity checks
    if (buffer[0])
        return 4;
    if (strcmp((char*)&buffer[1], "CD001\001EL TORITO SPECIFICATION") != 0)
        return 5;

    // The Boot Catalog address is an absolute optical sector number.
    // Match the INT 13h/4Dh bounds check before issuing a catalog read.
    u32 lba = *(u32*)&buffer[0x47];
    if (!lba || lba >= drive->sectors)
        return 7;

    // And we read the Boot Catalog
    dop.lba = lba;
    dop.count = 1;
    ret = process_op(&dop);
    if (ret || dop.count != 1)
        return 7;

    // Validation entry
    if (buffer[0x00] != 0x01)
        return 8;   // Header
    if (buffer[0x1E] != 0x55)
        return 10;  // key 1
    if (buffer[0x1F] != 0xAA)
        return 10;  // key 2

    // The 16 little-endian words of the validation entry must sum to zero.
    u16 sum = 0;
    int i;
    for (i = 0; i < 0x20; i += 2)
        sum += buffer[i] | (buffer[i + 1] << 8);
    if (sum)
        return 10;

    // Prefer the default entry when it is a bootable x86 image. Hybrid
    // media may put a non-x86 default first and the PC image in a section.
    u8 *entry = buffer + 32;
    u8 media = entry[1];
    if (buffer[1] || entry[0] != 0x88) {
        // Search the measured first catalog block only. A generic PC BIOS
        // cannot interpret vendor selection criteria or their extensions.
        unsigned pos = 64;
        while (pos + 32 < sizeof(buffer)) {
            u8 *header = buffer + pos;
            if (header[0] != 0x90 && header[0] != 0x91)
                break;
            unsigned end = pos + 32 + 32U * *(u16*)&header[2];
            if (end > sizeof(buffer) || end == pos + 32)
                break;
            for (pos += 32; pos < end; pos += 32) {
                entry = buffer + pos;
                media = entry[1] & 0xf;
                if (!header[1] && entry[0] == 0x88 && media <= 4
                    && !(entry[1] & 0x30) && !entry[12])
                    goto selected;
            }
            if (header[0] == 0x91)
                break;
        }
        return buffer[1] ? 9 : 11;
    }
selected:;

    // Reject unsupported media types and empty BIOS boot images before
    // changing emulation state or measuring/loading the image.
    u16 nbsectors = *(u16*)&entry[6];
    if (media > 4 || !nbsectors)
        return 11;

    u16 boot_segment = *(u16*)&entry[2];
    if (!boot_segment)
        boot_segment = 0x07C0;
    if (!cdrom_boot_range_valid(boot_segment, nbsectors,
                                GET_BDA(mem_size_kb)))
        return 11;
    if (media && (!CONFIG_CDROM_EMU || !cdemu_drive_gf))
        return 13;

    /* measure 2048 bytes (one sector) */
    tpm_add_cdrom_catalog(MAKE_FLATPTR(GET_SEG(SS), buffer), sizeof(buffer));

    u16 load_count = nbsectors;
    u32 image_lba = *(u32*)&entry[8];

    if (cdrom_load_image(drive, image_lba, load_count,
                         MAKE_FLATPTR(boot_segment, 0), buffer))
        return 12;

    // Publish the selected drive only after the entire image was read.
    emulated_drive_gf = drive;
    CDEmu.load_segment = boot_segment;
    CDEmu.buffer_segment = 0;
    CDEmu.sector_count = load_count;
    CDEmu.ilba = image_lba;
    CDEmu.controller_index = drive->cntl_id / 2;
    CDEmu.device_spec = drive->cntl_id % 2;

    if (media == 0) {
        // No emulation requested - return success.
        CDEmu.emulated_drive = EXTSTART_CD + cdid;
        return 0;
    }

    // Set emulated drive id and increase bios installed hardware
    // number of devices
    if (media < 4) {
        // Floppy emulation
        CDEmu.emulated_drive = 0x00;
        // Save only floppy presence/count bits, preserving other equipment.
        CDEmuSavedEquipment = GET_BDA(equipment_list_flags) & 0xc1;
        set_equipment_flags(0xc1, FloppyCount ? 0x41 : 0x01);

        switch (media) {
        case 0x01:  // 1.2M floppy
            CDEmu.chs.sptcyl = 15;
            CDEmu.chs.cyllow = 79;
            CDEmu.chs.heads = 1;
            break;
        case 0x02:  // 1.44M floppy
            CDEmu.chs.sptcyl = 18;
            CDEmu.chs.cyllow = 79;
            CDEmu.chs.heads = 1;
            break;
        case 0x03:  // 2.88M floppy
            CDEmu.chs.sptcyl = 36;
            CDEmu.chs.cyllow = 79;
            CDEmu.chs.heads = 1;
            break;
        }
    } else {
        // Harddrive emulation
        CDEmu.emulated_drive = 0x80;
        SET_BDA(hdcount, GET_BDA(hdcount) + 1);

        // Peak at partition table to get chs.
        struct mbr_s *mbr = MAKE_FLATPTR(boot_segment, 0);
        CDEmu.chs.cyllow = mbr->partitions[0].last.cyllow;
        CDEmu.chs.sptcyl = mbr->partitions[0].last.sptcyl;
        CDEmu.chs.heads = mbr->partitions[0].last.heads;
    }

    // everything is ok, so from now on, the emulation is active
    CDEmu.media = media;
    dprintf(6, "cdemu media=%d\n", media);

    return 0;
}

// check if media is present and the drive is bootable.
// in case it is return the volume label.
char*
cdrom_media_info(struct drive_s *drive)
{
    ASSERT32FLAT();

    struct disk_op_s dop;
    memset(&dop, 0, sizeof(dop));
    dop.drive_fl = drive;

    // The volume label is optional: never run the extended spin-up loop
    // just to decorate a boot-menu entry.
    int ret = scsi_is_ready_now(&dop);
    if (ret)
        return NULL;

    // The primary and boot record descriptors are adjacent on this layout.
    // Fetch both in one command, without increasing the firmware stack.
    u8 *buffer = malloc_tmp(2 * CDROM_SECTOR_SIZE);
    if (!buffer)
        return NULL;
    char *volume = NULL;
    dop.command = CMD_READ;
    dop.lba = 0x10;
    dop.count = 2;
    dop.buf_fl = buffer;
    ret = process_op(&dop);
    if (ret || dop.count != 2)
        goto done;

    u8 *bootrec = buffer + CDROM_SECTOR_SIZE;
    if (bootrec[0] ||
        memcmp(bootrec + 1, "CD001\001EL TORITO SPECIFICATION",
               sizeof("CD001\001EL TORITO SPECIFICATION")))
        goto done;
    // ISO 9660 allows the primary descriptor anywhere in its descriptor
    // sequence. Keep the common two-block lookup, but allow intervening
    // descriptors before the PVD. Never search beyond a terminator,
    // non-ISO record, or a bounded optional menu-label probe.
    while (memcmp(buffer, "\001CD001\001", 7)) {
        if (buffer[0] == 255 || memcmp(buffer + 1, "CD001", 5)
            || dop.lba >= 63)
            goto done;
        dop.lba = dop.lba == 0x10 ? 0x12 : dop.lba + 1;
        dop.count = 1;
        ret = process_op(&dop);
        if (ret || dop.count != 1)
            goto done;
    }

    // The ISO 9660 volume identifier occupies exactly 32 bytes.
    buffer[40 + 32] = 0;
    volume = znprintf(33, "%s", buffer + 40);
    if (volume)
        nullTrailingSpace(volume);
done:
    free(buffer);
    return volume;
}
