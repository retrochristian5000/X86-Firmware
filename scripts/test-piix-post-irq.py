#!/usr/bin/env python3
"""Check the production PIIX POST routing write sequence with mocked ports."""
import pathlib
import os
import shlex
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
source = (ROOT / "src/fw/pciinit.c").read_text()
start = source.index("static void piix_isa_bridge_setup(")
end = source.index("\n}\n", start) + 3
function = source[start:end]

harness = r"""
#include <assert.h>
#include <stdint.h>
#include "fw/isa-irq.h"
typedef uint8_t u8;
struct pci_device { unsigned bdf, device; };
#define PCI_DEVICE_ID_INTEL_82371SB_0 0x7000
static unsigned board_mbirq, actual_mbirq;
static unsigned romfile_loadint(const char *name, unsigned fallback)
{
    (void)name;
    return board_mbirq ? board_mbirq : fallback;
}
#define PIIX_PORT_ELCR1 0x4d0
#define PIIX_PORT_ELCR2 0x4d1
#define dprintf(...) ((void)0)
static u8 piix_pci_irqs[4], elcr[2], routes[4];
static unsigned writes;
static void outb(unsigned val, unsigned port)
{
    assert(port == PIIX_PORT_ELCR1 || port == PIIX_PORT_ELCR2);
    assert(writes < 2);
    elcr[port - PIIX_PORT_ELCR1] = val;
    writes++;
}
static void pci_config_writeb(unsigned bdf, unsigned offset, unsigned irq)
{
    assert(bdf == 8);
    if (offset == 0x70) {
        assert(writes == 6);
        actual_mbirq = irq;
        writes++;
        return;
    }
    assert(offset >= 0x60 && offset <= 0x63);
    assert(writes >= 2);
    if (irq != 0x80)
        assert(elcr[irq >> 3] & (1U << (irq & 7)));
    routes[offset - 0x60] = irq;
    writes++;
}
""" + function + r"""
int main(void)
{
    const unsigned preferred[] = {10, 10, 11, 11};
    struct pci_device bridge = {8, PCI_DEVICE_ID_INTEL_82371SB_0};
    for (unsigned reserved = 0; reserved <= 0xffff; reserved++) {
        unsigned expected = 0;
        writes = 0;
        elcr[0] = elcr[1] = 0;
        for (unsigned i = 0; i < 4; i++) {
            routes[i] = 0x80;
            piix_pci_irqs[i] = piix_pirq_select(preferred[i], reserved, 1);
            if (piix_pci_irqs[i] != 0x80)
                expected |= 1U << piix_pci_irqs[i];
        }
        piix_isa_bridge_setup(&bridge, 0);
        assert(writes == 6);
        assert((unsigned)(elcr[0] | (elcr[1] << 8)) == expected);
        assert(!(expected & reserved));
        for (unsigned i = 0; i < 4; i++)
            assert(routes[i] == piix_pci_irqs[i]);
    }
    /* The board's fixed configuration must be programmed by POST.
       Only the two supported topology values are accepted, never PIIX4. */
    for (unsigned value = 0; value <= 255; value++) {
        for (unsigned piix3 = 0; piix3 < 2; piix3++) {
            bridge.device = piix3 ? PCI_DEVICE_ID_INTEL_82371SB_0 : 0x7110;
            board_mbirq = value;
            writes = 0;
            actual_mbirq = 0;
            piix_isa_bridge_setup(&bridge, 0);
            unsigned expected = piix3 && (value == 0x0f || value == 0xa0)
                ? value : 0;
            assert(actual_mbirq == expected && writes == 6 + !!expected);
        }
    }
    return 0;
}
"""

with tempfile.TemporaryDirectory() as directory:
    path = pathlib.Path(directory)
    (path / "test.c").write_text(harness)
    subprocess.run(
        shlex.split(os.environ.get("CC", "cc"))
        + ["-std=c99", "-Wall", "-Wextra", "-Werror",
           "-Wno-unused-parameter", "-I", str(ROOT / "src"),
           str(path / "test.c"), "-o", str(path / "test")],
        check=True,
    )
    subprocess.run([str(path / "test")], check=True, cwd=path)
print("PIIX POST IRQ ordering: 65536 reservation masks and 512 board MIRQ0 cases passed")
