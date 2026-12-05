#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise ATA PIO/DMA command failure accounting using mocked transfers."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/hw/ata.c").read_text()
start = source.index("static int\nata_pio_cmd_data(")
end = source.index("// Read/write count blocks from a harddrive.", start)
program = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
typedef uint8_t u8;
typedef uint16_t u16;
#define CONFIG_ATA_DMA 1
#define ATA_CB_DC_HD15 8
#define ATA_CB_DC_NIEN 2
#define ATA_CB_DC 6
#define DISK_SECTOR_SIZE 512
#define GET_GLOBALFLAT(x) (x)
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
struct drive_s { int unused; };
struct ata_channel_s { u16 iobase1, iobase2; };
struct atadrive_s {
    struct drive_s drive;
    struct ata_channel_s *chan_gf;
};
struct disk_op_s { struct drive_s *drive_fl; u16 count; };
struct ata_pio_command { int unused; };
static int command_ret, wait_ret, transfer_ret, dma_ret;
static unsigned commands, waits, transfers, dmas, writes;
static u8 last_control;
static int send_cmd(struct atadrive_s *drive, struct ata_pio_command *cmd)
{
    (void)drive; (void)cmd;
    commands++;
    return command_ret;
}
static int ata_wait_data(u16 port)
{
    assert(port == 0x1f0);
    waits++;
    return wait_ret;
}
static void outb(u8 val, u16 port)
{
    assert(port == 0x3f6);
    writes++;
    last_control = val;
}
static int ata_pio_transfer(struct disk_op_s *op, int iswrite, int blocksize)
{
    (void)iswrite;
    assert(blocksize == 512);
    transfers++;
    if (transfer_ret)
        op->count = 1;
    return transfer_ret;
}
static int ata_dma_transfer(struct disk_op_s *op)
{
    (void)op;
    dmas++;
    return dma_ret;
}
""" + source[start:end] + r"""
static void run(int dma, int cmd, int wait, int xfer, int want,
                u16 count, unsigned want_wait, unsigned want_transfer)
{
    struct ata_channel_s chan = { 0x1f0, 0x3f0 };
    struct atadrive_s drive = { .chan_gf = &chan };
    struct disk_op_s op = { .drive_fl = &drive.drive, .count = 4 };
    struct ata_pio_command request = {0};
    command_ret = cmd;
    wait_ret = wait;
    transfer_ret = dma_ret = xfer;
    commands = waits = transfers = dmas = writes = 0;
    int ret = dma ? ata_dma_cmd_data(&op, &request)
                  : ata_pio_cmd_data(&op, 0, &request);
    assert(ret == want && op.count == count && commands == 1);
    assert(waits == want_wait);
    assert((dma ? dmas : transfers) == want_transfer);
    assert(dma ? writes == 0 : writes == 2 && last_control == ATA_CB_DC_HD15);
}
int main(void)
{
    run(0, -1, 0, 0, -1, 0, 0, 0);
    run(0, 0, -4, 0, -4, 0, 1, 0);
    run(0, 0, 0, -6, -6, 1, 1, 1);
    run(0, 0, 0, 0, 0, 4, 1, 1);
    run(1, -1, 0, 0, -1, 0, 0, 0);
    run(1, 0, 0, -1, -1, 0, 0, 1);
    run(1, 0, 0, 0, 0, 4, 0, 1);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-ata-count-") as tmp:
    work = Path(tmp)
    (work / "test.c").write_text(program)
    subprocess.run(["cc", "-std=gnu99", "-Wall", "-Wextra", "-Werror",
                    str(work / "test.c"), "-o", str(work / "test")], check=True)
    subprocess.run([str(work / "test")], check=True)
print("SeaBIOS ATA command count checks passed")
