#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise the real ATAPI BIOS reset dispatch, including shared-channel safety."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
ata = (root / "src/hw/ata.c").read_text()
header = (root / "src/hw/ata.h").read_text()
regs = "\n".join(line for line in header.splitlines()
                 if line.startswith(("#define ATA_CB_", "#define ATA_CMD_")))
code = ata[ata.index("// Low-level atapi command transmit function."):
           ata.index(" * ATA detect and init")]
code = code[:code.rindex("/***")]
program = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_ATA 1
#define ATAPI_PIO_LIMIT 63488
#define ATAPI_REASON_MASK 7
#define CMD_RESET 0
#define CMD_READ 2
#define CMD_WRITE 3
#define CMD_FORMAT 5
#define DISK_RET_SUCCESS 0
#define DISK_RET_EPARAM 1
#define DISK_RET_EWRITEPROTECT 3
#define DISK_RET_EBADTRACK 12
#define DISK_RET_ECONTROLLER 0x20
#define DISK_RET_ETIMEOUT 0x80
#define DISK_RET_ENOTREADY 0xaa
#define GET_GLOBALFLAT(x) (x)
#define container_of(ptr, type, field) ((type *)((char *)(ptr)-offsetof(type,field)))
#define MAKE_FLATPTR(seg, p) (p)
#define GET_SEG(seg) 0
#define dprintf(...) ((void)0)
""" + regs + r"""
struct drive_s { int dummy; };
struct ata_channel_s { u16 iobase1, iobase2; };
struct atadrive_s { struct drive_s drive; struct ata_channel_s *chan_gf;
                     u8 slave, packet_size; };
struct disk_op_s { struct drive_s *drive_fl; void *buf_fl; u8 command; u16 count; };
struct ata_pio_command { u8 lba_mid, lba_high, command; };
enum { BASE = 0x170, ALT = 0x374 };
static unsigned selected, selections, resets, irq_writes, delay_calls, fills;
static int initial, final_status;
static u8 cl, ch, diagnostic;
static u8 inb(u16 port)
{
    switch (port) {
    case ALT + ATA_CB_ASTAT: return initial;
    case BASE + ATA_CB_DH: return 0xa0 | (selected << 4);
    case BASE + ATA_CB_CL: return cl;
    case BASE + ATA_CB_CH: return ch;
    case BASE + ATA_CB_ERR: return diagnostic;
    case BASE + ATA_CB_SC:
    case BASE + ATA_CB_SN: return 1;
    default: assert(0); return 0;
    }
}
static void outb(u8 value, u16 port)
{
    if (port == BASE + ATA_CB_DH) {
        assert(!(initial & (ATA_CB_STAT_BSY | ATA_CB_STAT_DRQ)));
        selections++;
        selected = !!(value & 0x10);
    } else if (port == BASE + ATA_CB_CMD) {
        assert(value == ATA_CMD_DEVICE_RESET);
        resets++;
    } else {
        assert(port == ALT + ATA_CB_DC);
        assert(value == (irq_writes ? ATA_CB_DC_HD15 :
                         ATA_CB_DC_HD15 | ATA_CB_DC_NIEN));
        irq_writes++;
    }
}
static void ndelay(unsigned delay) { assert(delay == 400); delay_calls++; }
static int ndelay_await_not_bsy(u16 base)
{ assert(base == BASE); assert(resets == 1); return final_status; }
static int scsi_fill_cmd(struct disk_op_s *op, void *cmd, int len)
{ (void)op; (void)cmd; (void)len; fills++; return -1; }
static int default_process_op(struct disk_op_s *op)
{ (void)op; return 0; }
static int send_cmd(struct atadrive_s *d, struct ata_pio_command *cmd)
{ (void)d; (void)cmd; assert(0); return -1; }
static int ata_wait_data(u16 base) { (void)base; assert(0); return -1; }
static void outsw_fl(u16 p, void *v, int n)
{ (void)p; (void)v; (void)n; assert(0); }
static int atapi_read_phases(struct disk_op_s *op, int bs, u16 lim, u16 b, u16 a)
{ (void)op; (void)bs; (void)lim; (void)b; (void)a; assert(0); return -1; }
""" + code + r"""
int main(void)
{
    struct ata_channel_s channel={BASE, ALT};
    struct atadrive_s drive={.chan_gf=&channel,.packet_size=12};
    struct disk_op_s op={.drive_fl=&drive.drive,.command=CMD_RESET};
    unsigned cases=0;
    for (unsigned slave=0; slave<2; slave++)
    for (unsigned oldsel=0; oldsel<2; oldsel++)
    for (unsigned status=0; status<256; status++)
    for (unsigned completion=0; completion<5; completion++) {
        drive.slave=slave; selected=oldsel; initial=status;
        cl=0x14; ch=0xeb; diagnostic=1; final_status=0;
        if (completion==1) final_status=-1;
        if (completion==2) final_status=ATA_CB_STAT_DRQ;
        if (completion==3) diagnostic=4;
        if (completion==4) ch=0;
        selections=resets=irq_writes=delay_calls=fills=0;
        int ret=ata_atapi_process_op(&op);
        if ((status & ATA_CB_STAT_BSY) ||
            ((status & ATA_CB_STAT_DRQ) && oldsel!=slave)) {
            assert(ret==DISK_RET_ENOTREADY);
            assert(!resets && !selections && !irq_writes);
        } else {
            int expected=completion==0 ? DISK_RET_SUCCESS :
                         completion==1 ? DISK_RET_ETIMEOUT : DISK_RET_ECONTROLLER;
            assert(ret==expected);
            assert(selected==slave && resets==1 && irq_writes==2);
            assert(selections==!(status & ATA_CB_STAT_DRQ));
        }
        assert(!fills); /* no SCSI packet; a DEVICE RESET is a taskfile command */
        cases++;
    }
    printf("%u ATAPI device reset and shared-channel cases passed\n",cases);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / "reset.c"
    binary = Path(tmp) / "reset"
    source.write_text(program)
    subprocess.run(["cc", "-std=gnu11", str(source), "-o", str(binary)],
                   check=True)
    subprocess.run([str(binary)], check=True)
