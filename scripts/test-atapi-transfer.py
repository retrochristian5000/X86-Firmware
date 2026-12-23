#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check AHCI descriptor preparation and legacy ATAPI non-data handling."""

from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/hw/ahci.c").read_text(encoding="utf-8")
start = source.index("static int\nahci_prepare_transfer(")
end = source.index("// submit ahci command", start)
# Use the actual structure layouts and command flag definitions.
header = (ROOT / "src/hw/ahci.h").read_text(encoding="utf-8")
header = header.replace('#include "block.h" // struct drive_s', "")
header = header.replace('#include "types.h" // u32', "")
program = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint32_t u32;
struct drive_s { int dummy; };
struct disk_op_s;
""" + header + source[start:end].replace("(u32)buffer", "(u32)(uintptr_t)buffer") + r"""
int main(void)
{
    /* The flexible PRDT array has one entry, just like the firmware. */
    union {
        struct ahci_cmd_s cmd;
        uint32_t words[(sizeof(struct ahci_cmd_s) + 16) / 4];
    } storage;
    struct ahci_cmd_s *cmd = &storage.cmd;
    struct ahci_list_s list;
    void *buffer = (void *)(uintptr_t)0x10000;
    memset(&storage, 0xff, sizeof(storage));
    memset(&list, 0xff, sizeof(list));

    assert(!ahci_prepare_transfer(cmd, &list, 0, 1, 0, 0));
    assert(list.flags == (AHCI_CMD_ATAPI | 5));
    assert(!list.bytes && !cmd->prdt[0].base && !cmd->prdt[0].flags);
    assert(!cmd->prdt[0].baseu && !cmd->prdt[0].res);
    assert(!ahci_prepare_transfer(cmd, &list, 0, 1, buffer, 2048));
    assert(list.flags == ((1u << 16) | AHCI_CMD_ATAPI | 5));
    assert(cmd->prdt[0].base == 0x10000 && cmd->prdt[0].flags == 2047);
    assert(!ahci_prepare_transfer(cmd, &list, 1, 0, buffer, 65536));
    assert(list.flags == ((1u << 16) | AHCI_CMD_WRITE | 5));
    assert(cmd->prdt[0].flags == 65535);
    assert(!ahci_prepare_transfer(cmd, &list, 0, 0, buffer, 4u << 20));
    assert(cmd->prdt[0].flags == 0x3fffff);
    assert(ahci_prepare_transfer(cmd, &list, 0, 0, buffer, (4u << 20) + 2));
    assert(ahci_prepare_transfer(cmd, &list, 0, 0, buffer, 3));
    assert(ahci_prepare_transfer(cmd, &list, 0, 0, 0, 2048));
    assert(!ahci_prepare_transfer(cmd, &list, 0, 0, 0, 0));
    assert(list.flags == 5 && !cmd->prdt[0].flags);
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-atapi-") as temp:
    test = Path(temp) / "test.c"
    binary = Path(temp) / "test"
    test.write_text(program, encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(test), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

ata = (ROOT / "src/hw/ata.c").read_text(encoding="utf-8")
pio = ata[ata.index("static int\nata_pio_transfer("):]
assert pio.index("if (!count)") < pio.index("for (;;) {")
packet = ata[ata.index("int\nata_atapi_process_op("):]
assert "ATAPI_REASON_MASK) != ATA_CB_SC_P_CD" in packet
assert packet.index("atapi_read_phases(op,") < packet.index("fail:")
assert "outb(ATA_CB_DC_HD15, iobase2+ATA_CB_DC);" in packet
print("ATAPI descriptor and non-data command checks passed")


# Execute the actual legacy ATAPI phase loop with scripted taskfile values.
start = ata.index("#define ATAPI_PIO_LIMIT")
end = ata.index("// Low-level atapi command transmit function.", start)
header = (ROOT / "src/hw/ata.h").read_text(encoding="utf-8")
regs = "\n".join(line for line in header.splitlines()
                 if line.startswith("#define ATA_CB_"))
phase_test = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CDROM_SECTOR_SIZE 2048
#define CONFIG_ATA_PIO32 1
#define dprintf(...) ((void)0)
#define SET_FLATPTR(p, v) ((p) = (v))
""" + regs + r"""
#define CMD_READ 0x02
#define CMD_REQUEST_SENSE 0x21
struct disk_op_s { u16 count; void *buf_fl; int command; };
static int command = CMD_READ;
struct phase { int status, reason; u16 bytes; };
static struct phase phases[5];
static unsigned next, active, calls, moved;
static u8 buffer[65537];
static int pause_await_not_bsy(u16 base, u16 alt)
{
    (void)base;
    (void)alt;
    assert(next < 5);
    active = next++;
    return phases[active].status;
}
static u8 inb(u16 reg)
{
    switch (reg) {
    case ATA_CB_SC: return phases[active].reason;
    case ATA_CB_CL: return phases[active].bytes;
    case ATA_CB_CH: return phases[active].bytes >> 8;
    case ATA_CB_ERR: return 0x20;
    default: assert(0); return 0;
    }
}
static void transfer(void *p, unsigned bytes)
{
    assert(p == buffer + moved);
    assert(moved + bytes < sizeof(buffer));
    memset(p, 0x5a, bytes);
    moved += bytes;
    calls++;
}
static void insl_fl(u16 port, void *p, u16 count)
{
    (void)port;
    transfer(p, count * 4u);
}
static void insw_fl(u16 port, void *p, u16 count)
{
    (void)port;
    transfer(p, count * 2u);
}
static u16 inw(u16 port)
{
    (void)port;
    moved++;
    calls++;
    return 0xee5a;
}
""" + ata[start:end] + r"""
static const struct phase done = { ATA_CB_STAT_RDY, 3, 0 };
static struct phase data(u16 bytes)
{
    return (struct phase){ ATA_CB_STAT_DRQ, 2, bytes };
}
static void check(int blocksize, u16 count, u16 limit, int result,
                  unsigned expected_count, unsigned expected_moved,
                  unsigned expected_phases)
{
    struct disk_op_s op = { count, buffer, command };
    next = active = calls = moved = 0;
    memset(buffer, 0, sizeof(buffer));
    assert(atapi_read_phases(&op, blocksize, limit, 0, 0) == result);
    assert(op.count == expected_count);
    assert(moved == expected_moved && next == expected_phases);
    for (unsigned i = 0; i < moved; i++)
        assert(buffer[i] == 0x5a);
    assert(buffer[moved] == 0);
}
int main(void)
{
    phases[0] = data(ATAPI_PIO_LIMIT);
    phases[1] = data(2048);
    phases[2] = done;
    check(2048, 32, ATAPI_PIO_LIMIT, 0, 32, 65536, 3);
    assert(calls == 2);

    phases[0] = data(512);
    phases[1] = data(1536);
    phases[2] = done;
    check(2048, 1, 2048, 0, 1, 2048, 3);

    phases[0] = data(5);
    phases[1] = done;
    check(5, 1, 5, 0, 1, 5, 2);

    phases[0] = done;
    check(0, 0, 0, 0, 0, 0, 1);
    check(2048, 1, 2048, -1, 0, 0, 1);

    phases[0] = data(2048);
    phases[1] = done;
    check(2048, 2, 4096, -1, 1, 2048, 2);
    phases[0] = data(0);
    check(2048, 1, 2048, -1, 0, 0, 1);
    phases[0] = data(4096);
    check(2048, 1, 2048, -1, 0, 0, 1);
    phases[0] = data(2048);
    phases[0].reason = 0;
    check(2048, 1, 2048, -1, 0, 0, 1);
    phases[0] = (struct phase){ ATA_CB_STAT_RDY, 1, 0 };
    check(0, 0, 0, -1, 0, 0, 1);

    // REQUEST SENSE may end after the 14 bytes through ASC/ASCQ.
    command = CMD_REQUEST_SENSE;
    phases[0] = data(18);
    phases[1] = done;
    check(18, 1, 18, 0, 1, 18, 2);
    phases[0] = data(14);
    phases[1] = done;
    check(18, 1, 18, 0, 1, 14, 2);
    phases[0] = data(12);
    phases[1] = done;
    check(18, 1, 18, -1, 0, 12, 2);
    // Ordinary reads must still deliver every byte.
    command = CMD_READ;
    phases[0] = data(14);
    phases[1] = done;
    check(18, 1, 18, -1, 0, 14, 2);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-atapi-phases-") as temp:
    test = Path(temp) / "test.c"
    binary = Path(temp) / "test"
    test.write_text(phase_test, encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(test), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

print("ATA/ATAPI-4 PIO phase checks passed")


# READ(10) uses a padded 16-byte struct, but must fit a 12-byte packet.
# READ(16) must be rejected before writing any bytes into that packet.
blockcmd = (ROOT / "src/hw/blockcmd.c").read_text(encoding="utf-8")
start = blockcmd.index("int\nscsi_fill_cmd(")
end = blockcmd.index("// Determine if the command", start)
header = (ROOT / "src/hw/blockcmd.h").read_text(encoding="utf-8")
header = header.replace('#include "types.h" // u8', "")
cdb_test = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define PACKED __attribute__((packed))
#define MODESEGMENT 0
#define CMD_READ 2
#define CMD_WRITE 3
#define CMD_SCSI 0x20
#define CMD_REQUEST_SENSE 0x21
#define CMD_TEST_UNIT_READY 0x22
#define CMD_READ_CAPACITY 0x23
#define CMD_EJECT 0x24
#define GET_FLATPTR(p) (p)
#define cpu_to_be16(x) __builtin_bswap16(x)
#define cpu_to_be32(x) __builtin_bswap32(x)
#define cpu_to_be64(x) __builtin_bswap64(x)
""" + header + r"""
struct drive_s { u16 blksize; };
struct disk_op_s {
    int command;
    u16 count;
    u64 lba;
    struct drive_s *drive_fl;
    void *cdbcmd;
    u16 blocksize;
};
""" + blockcmd[start:end] + r"""
int main(void)
{
    struct drive_s drive = { 2048 };
    struct disk_op_s op = { .command = CMD_READ, .count = 2,
                            .lba = 0x123456, .drive_fl = &drive };
    u8 packet[16];
    memset(packet, 0xa5, sizeof(packet));
    assert(scsi_fill_cmd(&op, packet, 12) == 2048);
    assert(packet[0] == CDB_CMD_READ_10 && packet[4] == 0x34);
    assert(packet[5] == 0x56 && packet[8] == 2);
    for (unsigned i = 12; i < 16; i++)
        assert(packet[i] == 0xa5);
    op.lba = 0x100000000ULL;
    memset(packet, 0xa5, sizeof(packet));
    assert(scsi_fill_cmd(&op, packet, 12) == -1);
    for (unsigned i = 0; i < sizeof(packet); i++)
        assert(packet[i] == 0xa5);
    assert(scsi_fill_cmd(&op, packet, 16) == 2048);
    assert(packet[0] == CDB_CMD_READ_16);

    // REQUEST SENSE and TEST UNIT READY are built in every mode and fit
    // a 12-byte ATAPI packet without touching bytes beyond it.
    op.command = CMD_REQUEST_SENSE;
    op.count = 1;
    memset(packet, 0xa5, sizeof(packet));
    assert(scsi_fill_cmd(&op, packet, 12) == 18);
    assert(packet[0] == CDB_CMD_REQUEST_SENSE && packet[4] == 18);
    for (unsigned i = 1; i < 12; i++)
        assert(i == 4 || packet[i] == 0);
    for (unsigned i = 12; i < 16; i++)
        assert(packet[i] == 0xa5);
    assert(scsi_fill_cmd(&op, packet, 5) == -1);
    op.command = CMD_TEST_UNIT_READY;
    op.count = 0;
    memset(packet, 0xa5, sizeof(packet));
    assert(scsi_fill_cmd(&op, packet, 12) == 0);
    for (unsigned i = 0; i < 12; i++)
        assert(packet[i] == 0);
    assert(packet[12] == 0xa5);
    op.command = CMD_READ_CAPACITY;
    op.count = 1;
    memset(packet, 0xa5, sizeof(packet));
    assert(scsi_fill_cmd(&op, packet, 12) == 8);
    assert(packet[0] == CDB_CMD_READ_CAPACITY);
    for (unsigned i = 1; i < 12; i++)
        assert(packet[i] == 0);
    assert(packet[12] == 0xa5);
    op.command = CMD_EJECT;
    op.count = 0;
    memset(packet, 0xa5, sizeof(packet));
    assert(scsi_fill_cmd(&op, packet, 12) == 0);
    assert(packet[0] == CDB_CMD_START_STOP_UNIT && packet[4] == 0x02);
    for (unsigned i = 1; i < 12; i++)
        assert(i == 4 || packet[i] == 0);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-atapi-cdb-") as temp:
    test = Path(temp) / "test.c"
    binary = Path(temp) / "test"
    test.write_text(cdb_test, encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(test), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("ATAPI CDB length checks passed")

# Verify negotiated lengths and the actual PACKET transmit path.
packet_size_func = header = (ROOT / "src/hw/ata.h").read_text(encoding="utf-8")
packet_size_func = header[header.index("static inline unsigned int\nata_packet_size("):
                          header.index("// ata.c")]
start = ata.index("int\nata_atapi_process_op(")
end = ata.index("\n\n/****************************************************************", start)
packet_test = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_ATA 1
#define CMD_RESET 0
#define CMD_READ 2
#define CMD_WRITE 3
#define CMD_FORMAT 5
#define DISK_RET_EPARAM 1
#define DISK_RET_EWRITEPROTECT 3
#define DISK_RET_EBADTRACK 12
#define DISK_RET_SUCCESS 0
#define ATA_CMD_PACKET 0xa0
#define ATAPI_PIO_LIMIT 0xf800
#define ATAPI_REASON_MASK 7
#define GET_GLOBALFLAT(x) (x)
#define GET_SEG(x) 0
#define MAKE_FLATPTR(seg, x) (x)
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define dprintf(...) ((void)0)
""" + regs + "\n" + packet_size_func + r"""
struct drive_s { int unused; };
struct ata_channel_s { u16 iobase1, iobase2; };
struct atadrive_s {
    struct drive_s drive;
    struct ata_channel_s *chan_gf;
    u8 packet_size;
};
struct disk_op_s {
    struct drive_s *drive_fl;
    u16 command, count;
    void *buf_fl;
};
struct ata_pio_command { u8 lba_mid, lba_high, command; };
static unsigned expected, sent, writes, phases;
static int atapi_device_reset(struct atadrive_s *d)
{
    (void)d;
    assert(0); /* reset path is exercised by test-atapi-device-reset.py */
    return DISK_RET_EPARAM;
}
static int scsi_fill_cmd(struct disk_op_s *op, void *buf, int len)
{
    (void)op;
    assert((unsigned)len == expected);
    memset(buf, 0, len);
    ((u8 *)buf)[0] = 0x28;
    return 2048;
}
static int default_process_op(struct disk_op_s *op)
{
    (void)op;
    return DISK_RET_EPARAM;
}
static void outb(u8 v, u16 port)
{
    assert(port == 0x376);
    assert(v == (writes ? ATA_CB_DC_HD15 :
                 ATA_CB_DC_HD15 | ATA_CB_DC_NIEN));
    writes++;
}
static int send_cmd(struct atadrive_s *d, struct ata_pio_command *c)
{
    (void)d;
    assert(c->command == ATA_CMD_PACKET && c->lba_high == 8);
    return 0;
}
static int ata_wait_data(u16 port)
{
    assert(port == 0x170);
    return 0;
}
static u8 inb(u16 port)
{
    assert(port == 0x170 + ATA_CB_SC);
    return ATA_CB_SC_P_CD;
}
static void outsw_fl(u16 port, void *buf, unsigned words)
{
    assert(port == 0x170 && words * 2 == expected);
    assert(((u8 *)buf)[0] == 0x28);
    for (unsigned i = 1; i < expected; i++)
        assert(((u8 *)buf)[i] == 0);
    sent = words * 2;
}
static int atapi_read_phases(struct disk_op_s *op, int size, u16 limit,
                             u16 p1, u16 p2)
{
    assert(op->count == 1 && size == 2048 && limit == 2048);
    assert(p1 == 0x170 && p2 == 0x374);
    phases++;
    return 0;
}
""" + ata[start:end] + r"""
int main(void)
{
    for (unsigned word = 0; word < 65536; word++) {
        unsigned size = (word & 3) == 0 ? 12 :
                        (word & 3) == 1 ? 16 : 0;
        assert(ata_packet_size(word) == size);
        assert(ata_packet_irq_drq(word) == ((word & 0x60) == 0x20));
    }
    struct ata_channel_s channel = { 0x170, 0x374 };
    struct atadrive_s drive = { .chan_gf = &channel };
    u8 buffer[2048];
    struct disk_op_s op = { &drive.drive, CMD_READ, 1, buffer };
    for (expected = 12; expected <= 16; expected += 4) {
        drive.packet_size = expected;
        sent = writes = phases = 0;
        assert(ata_atapi_process_op(&op) == 0);
        assert(sent == expected && writes == 2 && phases == 1);
    }
    drive.packet_size = 0;
    sent = writes = phases = 0;
    assert(ata_atapi_process_op(&op) == DISK_RET_EPARAM);
    assert(!sent && !writes && !phases);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-atapi-packet-") as temp:
    test = Path(temp) / "test.c"
    binary = Path(temp) / "test"
    test.write_text(packet_test, encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(test), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("ATAPI negotiated packet size checks passed")

# Exercise actual AHCI PACKET preparation. Required DMADIR is the
# device-to-host bit, not the W bit in the AHCI command header.
fis_start = source.index("static void sata_prep_atapi(")
fis_end = source.index("// ahci register access helpers", fis_start)
op_start = source.index("int ahci_atapi_process_op(")
op_end = source.index("// read/write count blocks", op_start)
ahci_header = (ROOT / "src/hw/ahci.h").read_text(encoding="utf-8")
ahci_header = ahci_header.replace('#include "block.h" // struct drive_s', "")
ahci_header = ahci_header.replace('#include "types.h" // u32', "")
packet_test = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
struct drive_s { int dummy; };
struct disk_op_s {
    struct drive_s *drive_fl;
    int command;
    u16 count;
    void *buf_fl;
};
#define CONFIG_AHCI 1
#define CMD_READ 2
#define CMD_WRITE 3
#define CMD_FORMAT 5
#define CMD_TEST_UNIT_READY 0x22
#define DISK_RET_SUCCESS 0
#define DISK_RET_EPARAM 1
#define DISK_RET_EWRITEPROTECT 3
#define DISK_RET_EBADTRACK 0x0c
#define ATA_CMD_PACKET 0xa0
#define memset_fl memset
#define container_of(ptr, type, field) ((type *)((char *)(ptr)-offsetof(type,field)))
""" + ahci_header + r"""
static int blocksize, fills, submits;
static unsigned wanted_size;
static u8 wanted_feature;
static u32 wanted_total;
static int scsi_fill_cmd(struct disk_op_s *op, void *cmd, int maxcdb)
{
    (void)op;
    assert((unsigned)maxcdb == wanted_size);
    for (unsigned i=0; i<16; i++)
        assert(((u8 *)cmd)[i] == 0);
    memset(cmd, 0x5a, maxcdb);
    fills++;
    return blocksize;
}
static int default_process_op(struct disk_op_s *op)
{ (void)op; return 1; }
static int ahci_command(struct ahci_port_s *port, int iswrite, int isatapi,
                        void *buffer, u32 total)
{
    (void)buffer;
    assert(!iswrite && isatapi && total == wanted_total);
    assert(port->cmd->fis.feature == wanted_feature);
    assert(port->cmd->fis.command == ATA_CMD_PACKET);
    assert(port->cmd->fis.lba_mid == (u8)blocksize);
    assert(port->cmd->fis.lba_high == (blocksize >> 8));
    for (unsigned i=wanted_size; i<16; i++)
        assert(port->cmd->atapi[i] == 0);
    submits++;
    return 0;
}
""" + source[fis_start:fis_end] + source[op_start:op_end] + r"""
int main(void)
{
    struct ahci_cmd_s cmd;
    struct ahci_port_s port = {.cmd=&cmd};
    struct disk_op_s op = {.drive_fl=&port.drive, .count=1,
                            .buf_fl=(void *)(uintptr_t)0x10000};
    for (unsigned size=12; size<=16; size+=4) {
        wanted_size = port.atapi_packet_size = size;
        for (unsigned required=0; required<2; required++) {
            port.atapi_dmadir=required;
            for (unsigned count=0; count<=2; count++) {
                op.command=CMD_READ;
                op.count=count;
                blocksize=2048;
                wanted_total=count*2048;
                wanted_feature=1|(count && required ? 4:0);
                memset(&cmd, 0xff, sizeof(cmd));
                fills=submits=0;
                assert(!ahci_atapi_process_op(&op));
                assert(fills==1 && submits==(count!=0));
            }
            op.command=CMD_TEST_UNIT_READY;
            op.count=0;
            blocksize=0;
            wanted_total=0;
            wanted_feature=1;
            memset(&cmd, 0xff, sizeof(cmd));
            fills=submits=0;
            assert(!ahci_atapi_process_op(&op) && fills==1 && submits==1);
            for (int command=CMD_WRITE; command<=CMD_FORMAT; command+=2) {
                op.command=command;
                op.count=1;
                fills=submits=0;
                assert(ahci_atapi_process_op(&op)==DISK_RET_EWRITEPROTECT);
                assert(!fills && !submits);
            }
        }
    }
    op.command=CMD_READ;
    port.atapi_packet_size=0;
    assert(ahci_atapi_process_op(&op)==DISK_RET_EPARAM);
    port.atapi_packet_size=13;
    assert(ahci_atapi_process_op(&op)==DISK_RET_EPARAM);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-ahci-packet-") as temp:
    test = Path(temp) / "test.c"
    binary = Path(temp) / "test"
    test.write_text(packet_test, encoding="utf-8")
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(test), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
assert "port->atapi_dmadir = !!(buffer[62] & (1 << 15))" in source
assert "port->atapi_packet_size = ata_packet_size(buffer[0])" in source
print("26 AHCI PACKET direction, length and read-only command cases passed")
