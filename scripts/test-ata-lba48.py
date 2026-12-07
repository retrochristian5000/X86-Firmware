#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check actual ATA read/write taskfiles across LBA28/48 boundaries."""
from pathlib import Path
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/hw/ata.c").read_text()
body = src[src.index("static int\nata_readwrite("):
           src.index("// Verify sectors without transferring data")]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint64_t u64;
#define GET_FLATPTR(x) (x)
#define DISK_RET_SUCCESS 0
#define DISK_RET_EADDRNOTFOUND 4
#define DISK_RET_EBADTRACK 12
#define DISK_RET_ECONTROLLER 0x20
#define DISK_SECTOR_SIZE 512
#define ATA_CB_DH_LBA 0x40
#define ATA_CMD_READ_SECTORS 0x20
#define ATA_CMD_WRITE_SECTORS 0x30
#define ATA_CMD_READ_SECTORS_EXT 0x24
#define ATA_CMD_WRITE_SECTORS_EXT 0x34
#define ATA_CMD_READ_DMA 0xc8
#define ATA_CMD_WRITE_DMA 0xca
#define ATA_CMD_READ_DMA_EXT 0x25
#define ATA_CMD_WRITE_DMA_EXT 0x35
struct drive_s { u64 sectors; };
struct disk_op_s { struct drive_s *drive_fl; u64 lba; u16 count; };
struct ata_pio_command {
    u8 command, device, sector_count, lba_low, lba_mid, lba_high;
    u8 sector_count2, lba_low2, lba_mid2, lba_high2;
};
static unsigned attempts, commands;
static int pio;
static struct ata_pio_command last;
static int ata_try_dma(struct disk_op_s *op, int iswrite, int size)
{
    (void)op; (void)iswrite;
    assert(size == 512);
    attempts++;
    return pio;
}
static int ata_pio_cmd_data(struct disk_op_s *op, int iswrite,
                            struct ata_pio_command *cmd)
{
    (void)op; (void)iswrite;
    assert(pio);
    last = *cmd;
    commands++;
    return 0;
}
static int ata_dma_cmd_data(struct disk_op_s *op, struct ata_pio_command *cmd)
{
    (void)op;
    assert(!pio);
    last = *cmd;
    commands++;
    return 0;
}
"""
checks = r"""
static void run(u64 capacity, u64 lba, u16 count, int ext, int valid)
{
    for (pio = 0; pio <= 1; pio++) {
        for (int write = 0; write <= 1; write++) {
            struct drive_s drive = {capacity};
            struct disk_op_s op = {&drive, lba, count};
            attempts = commands = 0;
            int ret = ata_readwrite(&op, write);
            assert(ret == (valid ? 0 : DISK_RET_EADDRNOTFOUND));
            assert(attempts == (unsigned)valid && commands == (unsigned)valid);
            assert(op.count == (valid ? count : 0));
            if (!valid)
                continue;
            u8 expected = pio ? (ext ? (write ? 0x34 : 0x24)
                                      : (write ? 0x30 : 0x20))
                              : (ext ? (write ? 0x35 : 0x25)
                                      : (write ? 0xca : 0xc8));
            assert(last.command == expected);
            u64 decoded = (u64)last.lba_low | ((u64)last.lba_mid << 8)
                          | ((u64)last.lba_high << 16);
            if (ext) {
                decoded |= ((u64)last.lba_low2 << 24)
                           | ((u64)last.lba_mid2 << 32)
                           | ((u64)last.lba_high2 << 40);
                assert(last.device == 0x40);
                assert((last.sector_count | (last.sector_count2 << 8)) == count);
            } else {
                decoded |= (u64)(last.device & 0xf) << 24;
                assert(last.sector_count == count);
                assert(!last.sector_count2 && !last.lba_low2 &&
                       !last.lba_mid2 && !last.lba_high2);
            }
            assert(decoded == lba);
        }
    }
}
int main(void)
{
    const u64 limit = 1ULL << 48;
    run(976562500ULL, 0x0fffffffULL, 1, 0, 1);
    run(976562500ULL, 0x0fffffffULL, 2, 1, 1);
    run(976562500ULL, 0x10000000ULL, 1, 1, 1);
    run(976562500ULL, 976562499ULL, 1, 1, 1);
    run(976562500ULL, 976562499ULL, 2, 1, 0);
    run(1953125000ULL, 1953124999ULL, 1, 1, 1);
    run(5860000000ULL, 0xffffffffULL, 2, 1, 1);
    run(5860000000ULL, 0x100000000ULL, 1, 1, 1);
    run(5860000000ULL, 0x100000000ULL, 256, 1, 1);
    run(limit, limit - 1, 1, 1, 1);
    run(limit + 2, limit - 1, 2, 1, 0);
    run(limit + 2, limit, 1, 1, 0);
    run(UINT64_MAX, UINT64_MAX - 1, 2, 1, 0);
    // A started DMA engine must not be replaced by a PIO or DMA command.
    struct drive_s drive = {4096};
    for (int write = 0; write <= 1; write++) {
        struct disk_op_s op = {&drive, 0, 1};
        pio = -2;
        attempts = commands = 0;
        assert(ata_readwrite(&op, write) == DISK_RET_ECONTROLLER);
        assert(!op.count && attempts == 1 && !commands);
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-ata-lba48-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("ATA LBA28/48 taskfile: 52 read/write PIO/DMA cases and 2 busy-engine cases passed")
