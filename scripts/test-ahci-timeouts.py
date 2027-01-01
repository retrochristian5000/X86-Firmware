#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Every AHCI command wait must end: run the real ahci_command() against
scripted port registers (all-ones after an S3 wake or removal, a completion
that keeps reporting BSY, PxCMD.CR that never clears) and a clock that moves
with each register access."""

from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ahci_c = (ROOT / "src/hw/ahci.c").read_text(encoding="utf-8")
start = ahci_c.index("static int ahci_command(")
end = ahci_c.index("int ahci_atapi_process_op(", start)
function = ahci_c[start:end]

def defines(path, names):
    text = (ROOT / path).read_text(encoding="utf-8")
    out = []
    for name in names:
        m = re.search(r"^#define\s+%s\s+(.+?)\s*(//.*|/\*.*)?$" % name,
                      text, re.M)
        assert m, f"{name} not found in {path}"
        out.append(f"#define {name} {m.group(1)}")
    return "\n".join(out)

CONSTANTS = "\n".join([
    defines("src/hw/ahci.c", ["AHCI_REQUEST_TIMEOUT", "AHCI_RESET_TIMEOUT"]),
    defines("src/hw/ahci.h", ["PORT_IRQ_STAT", "PORT_CMD", "PORT_CMD_ISSUE",
                              "PORT_TFDATA", "PORT_SCR_ERR", "PORT_SCR_CTL",
                              "PORT_CMD_START", "PORT_CMD_LIST_ON", "PORT_IRQ_TF_ERR"]),
    defines("src/hw/ata.h", ["ATA_CB_STAT_BSY", "ATA_CB_STAT_RDY",
                             "ATA_CB_STAT_DF", "ATA_CB_STAT_ERR",
                             "ATA_CB_STAT_DRQ"]),
])

HARNESS = r"""
#include <setjmp.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint32_t u32;
%(constants)s

struct sata_cmd_fis { u8 reg, pmp_type; };
struct ahci_ctrl_s { int unused; };
struct ahci_cmd_s { struct sata_cmd_fis fis; };
struct ahci_fis_s { u8 psfis[0x20], rfis[0x20]; };
struct ahci_list_s { u32 base, baseu; };
struct ahci_port_s {
    struct ahci_ctrl_s *ctrl;
    struct ahci_list_s *list;
    struct ahci_fis_s *fis;
    struct ahci_cmd_s *cmd;
    u32 pnr;
};

#define GET_LOWFLAT(x) (x)
#define dprintf(...) ((void)0)

/* Milliseconds: each register access costs one, each yield one. */
static u32 now, accesses, timeouts;
static jmp_buf spin;
static void tick(void)
{
    now++;
    if (++accesses > 5000000)    /* far beyond every legitimate wait */
        longjmp(spin, 1);
}
static u32 timer_calc(u32 ms) { return now + ms; }
static int timer_check(u32 end) { return (int)(now - end) >= 0; }
static void yield(void) { tick(); }
static void mdelay(u32 ms) { now += ms; }
static void warn_timeout(void) { timeouts++; }

/* Scripted registers. */
static u32 irq_stat, tfdata, cmd_reg, all_ones, ci_clear_at, issued, writes, active_before, stops;
static u8 d2h_status;
static u32 ahci_port_readl(struct ahci_ctrl_s *c, u32 pnr, u32 reg)
{
    (void)c; (void)pnr;
    tick();
    if (all_ones)
        return 0xffffffff;
    switch (reg) {
    case PORT_IRQ_STAT: return irq_stat;
    case PORT_TFDATA: return issued && ci_clear_at && now>=ci_clear_at ? 0x50 : tfdata;
    case PORT_CMD_ISSUE: return active_before || (issued && now<ci_clear_at) ? 1 : 0;
    case PORT_CMD: return cmd_reg;
    default: return 0;
    }
}
static void ahci_port_writel(struct ahci_ctrl_s *c, u32 pnr, u32 reg, u32 v)
{
    (void)c; (void)pnr;
    tick(); writes++;
    if(reg==PORT_CMD_ISSUE && v==1) issued=1;
    if(reg==PORT_CMD && !(v&PORT_CMD_START)) stops++;
}
static int ahci_prepare_transfer(struct ahci_cmd_s *cmd, struct ahci_list_s *l,
                                 int w, int a, void *b, u32 s)
{
    (void)cmd; (void)l; (void)w; (void)a; (void)b; (void)s;
    return 0;
}

%(function)s

static struct ahci_ctrl_s ctrl;
static struct ahci_cmd_s cmd;
static struct ahci_fis_s fis;
static struct ahci_list_s list[1];
static struct ahci_port_s port = { &ctrl, list, &fis, &cmd, 0 };

static int run(const char *name, int want_rc, int want_timeouts, u32 max_ms)
{
    now = accesses = timeouts = issued = writes = stops = 0;
    if (setjmp(spin)) {
        printf("FAIL %%s: still waiting after %%u register accesses\n",
               name, accesses);
        return 1;
    }
    fis.rfis[2] = d2h_status;
    int rc = ahci_command(&port, 0, 0, NULL, 512);
    int ok = rc == want_rc && timeouts == (u32)want_timeouts && now <= max_ms;
    printf("%%s %%s: rc=%%d timeouts=%%u after %%u ms\n",
           ok ? "ok  " : "FAIL", name, rc, timeouts, now);
    return !ok;
}

int main(void)
{
    int bad = 0;
    /* Completed D2H FIS, drive ready: success without waiting. */
    all_ones = 0; irq_stat = 0x01; d2h_status = tfdata = 0x50; cmd_reg = 0;
    bad |= run("normal completion without DPS (FCH erratum 41)", 0, 0, 100);
    /* An early PIO Setup interrupt must not mean that data DMA completed. */
    irq_stat=0x02; tfdata=0x58; fis.psfis[2]=0x50; ci_clear_at=100;
    bad |= run("early PIO Setup, delayed slot retirement", 0, 0, 120);
    if (now<100) { puts("FAIL returned before CI cleared"); bad=1; }
    /* Successful completion need not produce the descriptor-processed bit. */
    irq_stat=0; tfdata=0x80; ci_clear_at=100;
    bad |= run("no interrupt, slot and task file complete", 0, 0, 120);
    ci_clear_at=0;
    irq_stat=0x01; tfdata=0x50;

    /* Registers read all ones: fail at once, no timeout needed. */
    all_ones = 1;
    bad |= run("controller not decoding (all ones)", -1, 0, 100);
    if(writes) { puts("FAIL wrote to dead controller"); bad=1; }
    all_ones=0; active_before=1;
    cmd.fis.reg=0xa5; list[0].base=0x12345678;
    bad |= run("inherited active slot", -1, 0, 100);
    if (writes || cmd.fis.reg!=0xa5 || list[0].base!=0x12345678) {
        puts("FAIL active DMA slot was modified"); bad=1;
    }
    active_before=0;
    /* Task-file error interrupts keep arriving with BSY set. */
    all_ones = 0; irq_stat = 0x40000000; tfdata = 0x80;
    bad |= run("completion stuck at BSY", -1, 1, AHCI_REQUEST_TIMEOUT + 100);
    if (!stops) { puts("FAIL timeout did not stop engine"); bad=1; }
    /* Error completion, then PxCMD.CR never clears in recovery. */
    irq_stat = 0x01; d2h_status = tfdata = 0x41; cmd_reg = PORT_CMD_LIST_ON;
    bad |= run("error recovery, CR stuck", -1, 1, AHCI_RESET_TIMEOUT + 100);
    /* Error completion, CR clears: recovery finishes, command fails. */
    cmd_reg = 0;
    bad |= run("error recovery, CR clears", -1, 0, 100);
    return bad;
}
"""

with tempfile.TemporaryDirectory(prefix="seabios-ahci-") as tmp:
    src = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    src.write_text(HARNESS % {"constants": CONSTANTS, "function": function})
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    # The driver stores a 32-bit firmware pointer and keeps
                    # the error byte only for its debug output.
                    "-Wno-unused-function", "-Wno-pointer-to-int-cast",
                    "-Wno-unused-but-set-variable",
                    "-o", str(exe), str(src)], check=True)
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    print(result.stdout, end="")
    if result.returncode:
        raise SystemExit("AHCI command waits are not bounded")
