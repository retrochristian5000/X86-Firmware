#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Run the real storage_ide_setup() over fake PCI device lists.

A native-mode IDE channel may be moved onto the ISA addresses (1F0h/3F6h,
170h/376h) only while no other controller decodes that range: an add-in
card beside compatibility-mode chipset IDE must keep its own BARs."""

from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
src = (ROOT / "src/fw/pciinit.c").read_text(encoding="utf-8")
start = src.index("// Legacy ISA IDE ranges given to a native-mode channel")
end = src.index("/* PIIX3/PIIX4 IDE */", start)
function = src[start:end]

def define(path, name):
    m = re.search(r"^#define\s+%s\s+(\S+)" % name,
                  (ROOT / path).read_text(encoding="utf-8"), re.M)
    assert m, name
    return f"#define {name} {m.group(1)}"

CONSTANTS = "\n".join([
    define("src/hw/ata.h", "PORT_ATA1_CMD_BASE"),
    define("src/hw/ata.h", "PORT_ATA1_CTRL_BASE"),
    define("src/hw/ata.h", "PORT_ATA2_CMD_BASE"),
    define("src/hw/ata.h", "PORT_ATA2_CTRL_BASE"),
    define("src/hw/pci_ids.h", "PCI_CLASS_STORAGE_IDE"),
])

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
%(constants)s
struct pci_device { u16 class; u8 prog_if; u32 bar[4]; };
static struct pci_device devs[4];
static int ndevs;
#define foreachpci(PCI) for (PCI = devs; PCI < devs + ndevs; PCI++)
#define dprintf(...) ((void)0)
static void pci_set_io_region_addr(struct pci_device *pci, int bar, u64 addr,
                                   int is64)
{
    (void)is64;
    pci->bar[bar] = (u32)addr;
}

%(function)s

#define ALLOC(i, n) (0xc000 + (i) * 0x40 + (n) * 8)
static int bad;
static void setup(int n, const u8 *progif)
{
    LegacyIdeMapped = 0;
    ndevs = n;
    for (int i = 0; i < n; i++) {
        devs[i].class = PCI_CLASS_STORAGE_IDE;
        devs[i].prog_if = progif[i];
        for (int b = 0; b < 4; b++)
            devs[i].bar[b] = ALLOC(i, b);   /* as assigned by the allocator */
    }
}
static void expect(const char *what, int dev, int bar, u32 want)
{
    if (devs[dev].bar[bar] != want) {
        printf("FAIL %%s: device %%d BAR%%d = %%04x, want %%04x\n",
               what, dev, bar, devs[dev].bar[bar], want);
        bad = 1;
    }
}
static void run_setup(int from)
{
    for (int i = from; i < ndevs; i++)
        storage_ide_setup(&devs[i], NULL);
}
int main(void)
{
    /* Chipset IDE in compatibility mode, add-in card native on both channels. */
    setup(2, (const u8[]){ 0x80, 0x8f });
    run_setup(1);
    for (int b = 0; b < 4; b++)
        expect("add-in card beside compatibility IDE", 1, b, ALLOC(1, b));
    /* The add-in card alone: map at the ISA addresses. */
    setup(1, (const u8[]){ 0x8f });
    run_setup(0);
    expect("lone native card", 0, 0, PORT_ATA1_CMD_BASE);
    expect("lone native card", 0, 1, PORT_ATA1_CTRL_BASE);
    expect("lone native card", 0, 2, PORT_ATA2_CMD_BASE);
    expect("lone native card", 0, 3, PORT_ATA2_CTRL_BASE);
    /* Two native cards: only the first takes the ISA addresses. */
    setup(2, (const u8[]){ 0x8f, 0x8f });
    run_setup(0);
    expect("first of two native cards", 0, 0, PORT_ATA1_CMD_BASE);
    expect("first of two native cards", 0, 2, PORT_ATA2_CMD_BASE);
    for (int b = 0; b < 4; b++)
        expect("second of two native cards", 1, b, ALLOC(1, b));
    /* Primary native, secondary compatibility on another device: the native
     * card may take only the primary range. */
    setup(2, (const u8[]){ 0x81, 0x8f });
    run_setup(1);
    expect("secondary owned elsewhere", 1, 0, PORT_ATA1_CMD_BASE);
    expect("secondary owned elsewhere", 1, 2, ALLOC(1, 2));
    setup(2, (const u8[]){ 0x84, 0x8f });
    run_setup(1);
    expect("primary owned elsewhere", 1, 0, ALLOC(1, 0));
    expect("primary owned elsewhere", 1, 2, PORT_ATA2_CMD_BASE);
    if (!bad)
        printf("IDE legacy BAR placement: all cases passed\n");
    return bad;
}
"""

with tempfile.TemporaryDirectory(prefix="seabios-ide-bars-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(HARNESS % {"constants": CONSTANTS, "function": function})
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-o", str(exe), str(c)], check=True)
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    print(result.stdout, end="")
    if result.returncode:
        raise SystemExit("native IDE BARs can clash with another controller")
