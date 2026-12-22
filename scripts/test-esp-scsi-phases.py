#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Run the real esp_scsi_process_op() against a model of the ESP/AM53C974.

After a DMA write the chip sets TC as soon as the data is in, while the
device is still in DATA OUT; only later does the bus enter STATUS.  An ICCS
issued before that is lost (as in current QEMU), so the driver must wait for
the STATUS phase.  Every command must also end if the device never answers."""

from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
esp_c = (ROOT / "src/hw/esp-scsi.c").read_text(encoding="utf-8")
consts = "\n".join(l for l in esp_c.splitlines()
                   if re.match(r"#define (ESP_\w+)\s", l))
start = esp_c.index("static void\nesp_scsi_dma(")
end = esp_c.index("static void\nesp_scsi_init_lun(", start)
driver = esp_c[start:end]

HARNESS = r"""
#include <setjmp.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_ESP_SCSI 1
#define DISK_RET_SUCCESS 0x00
#define DISK_RET_EBADTRACK 0x0c
#define DISK_RET_ENOTREADY 0xaa
#define DISK_RET_ETIMEOUT 0x80
#define CMD_READ 0x02
#define CMD_WRITE 0x03
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define GET_GLOBALFLAT(x) (x)
%(consts)s

struct drive_s { int unused; };
struct disk_op_s { struct drive_s *drive_fl; void *buf_fl; u16 count; u8 command; };
struct esp_lun_s { struct drive_s drive; void *pci; u8 target, lun; u32 iobase; };

/* Milliseconds: each port access and each usleep costs one. */
static u32 now, accesses, timeouts;
static jmp_buf spin;
static void tick(void)
{
    now++;
    if (++accesses > 2000000)
        longjmp(spin, 1);
}
static u32 timer_calc(u32 ms) { return now + ms; }
static int timer_check(u32 end) { return (int)(now - end) >= 0; }
static void usleep(u32 us) { (void)us; tick(); }
static void warn_timeout(void) { timeouts++; }

static int scsi_fill_cmd(struct disk_op_s *op, void *cdb, int len)
{
    memset(cdb, 0, len);
    ((u8 *)cdb)[0] = op->command == CMD_WRITE ? 0x2a : 0x28;
    return op->count ? 512 : 0;
}
static int scsi_is_read(struct disk_op_s *op) { return op->command != CMD_WRITE; }
static int default_process_op(struct disk_op_s *op) { (void)op; return -1; }

/* ESP model.  Phases: 0 DATA OUT, 1 DATA IN, 3 STATUS, 7 MESSAGE IN.
 * Status bits are the chip's, independent of the driver's names. */
#define MODEL_STAT_INT 0x80
#define MODEL_STAT_TC 0x10
enum { BUSFREE = 0x100 };
static int phase = BUSFREE, intr_pending, tc, rintr, completes_in;
static int write_latency, never_completes, lost_iccs;
static u8 fifo[2]; static int fifo_n;

static void enter_status(void)
{
    phase = 3; intr_pending = 1; rintr |= ESP_INTR_BS;
}
static void model_tick(void)
{
    if (completes_in > 0 && --completes_in == 0)
        enter_status();
}
static u8 inb(u32 port)
{
    tick(); model_tick();
    switch (port & 0xff) {
    case ESP_RSTAT:
        return (intr_pending ? MODEL_STAT_INT : 0) | (tc ? MODEL_STAT_TC : 0)
            | (phase == BUSFREE ? 0 : phase);
    case ESP_RINTR: {
        u8 v = rintr; rintr = 0; intr_pending = 0;   /* keeps TC and phase */
        return v;
    }
    case ESP_FIFO:
        return fifo_n ? fifo[2 - fifo_n--] : 0;
    }
    return 0;
}
static int last_count, last_data;
static void outb(u8 v, u32 port)
{
    tick(); model_tick();
    if ((port & 0xff) != ESP_CMD)
        return;
    switch (v) {
    case ESP_CMD_FLUSH: fifo_n = 0; break;
    case ESP_CMD_SELATN:
        tc = 0; intr_pending = 1; rintr = ESP_INTR_BS | ESP_INTR_FC;
        if (last_count)
            phase = last_data;            /* data phase follows */
        else if (never_completes)
            phase = 2;                    /* stuck in COMMAND */
        else
            phase = 3;
        break;
    case ESP_CMD_TI | ESP_CMD_DMA:
        tc = 1;                           /* all data moved by DMA */
        if (never_completes)
            break;
        if (phase == 0)
            completes_in = write_latency;  /* device still writing */
        else
            enter_status();
        break;
    case ESP_CMD_ICCS:
        if (phase != 3) {                 /* not in STATUS: lost */
            lost_iccs++;
            break;
        }
        fifo[0] = 0; fifo[1] = 0; fifo_n = 2;  /* status GOOD, COMMAND COMPLETE */
        phase = 7; intr_pending = 1; rintr = ESP_INTR_FC;
        break;
    case ESP_CMD_MSGACC: phase = BUSFREE; break;
    }
}
static void outl(u32 v, u32 port) { (void)v; (void)port; tick(); }

%(driver)s

static struct esp_lun_s lun;
static u8 buf[512];
static int run(const char *name, u8 command, u16 count, int latency, int stuck,
               int want, int want_timeouts)
{
    now = accesses = timeouts = lost_iccs = 0;
    phase = BUSFREE; tc = intr_pending = rintr = completes_in = 0;
    write_latency = latency; never_completes = stuck;
    last_count = count; last_data = command == CMD_WRITE ? 0 : 1;
    if (setjmp(spin)) {
        printf("FAIL %%s: still waiting after %%u port accesses"
               " (lost ICCS %%d)\n", name, accesses, lost_iccs);
        return 1;
    }
    struct disk_op_s op = { &lun.drive, buf, count, command };
    int rc = esp_scsi_process_op(&op);
    int ok = rc == want && timeouts == (u32)want_timeouts;
    printf("%%s %%s: rc=0x%%02x after %%u ms, lost ICCS %%d\n",
           ok ? "ok  " : "FAIL", name, rc, now, lost_iccs);
    return !ok;
}

int main(void)
{
    int bad = 0;
    bad |= run("read", CMD_READ, 1, 0, 0, DISK_RET_SUCCESS, 0);
    bad |= run("write, device done at once", CMD_WRITE, 1, 1, 0, DISK_RET_SUCCESS, 0);
    bad |= run("write, device still busy after TC", CMD_WRITE, 1, 200, 0,
               DISK_RET_SUCCESS, 0);
    bad |= run("no data phase", CMD_READ, 0, 0, 0, DISK_RET_SUCCESS, 0);
    bad |= run("device never completes", CMD_WRITE, 1, 0, 1, DISK_RET_ETIMEOUT, 1);
    return bad;
}
"""

with tempfile.TemporaryDirectory(prefix="seabios-esp-") as tmp:
    src = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    src.write_text(HARNESS % {"consts": consts, "driver": driver})
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    # The driver passes a 32-bit firmware buffer address.
                    "-Wno-unused-function", "-Wno-pointer-to-int-cast",
                    "-o", str(exe), str(src)], check=True)
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    print(result.stdout, end="")
    if result.returncode:
        raise SystemExit("ESP SCSI command sequence is not robust")
