#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual ATA PRD preflight policy with fixed addresses."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
headers = (root / 'src/hw/ata-prd.h').read_text() + "\n" + (
    root / 'src/hw/ata-bmdma-status.h').read_text()
program = r"""
#include <assert.h>
#include <stdint.h>
typedef uint32_t u32;
""" + headers + r"""
int main(void)
{
    assert(ata_dma_prd_count(0x10000, 512, 0x7000) == 1);
    assert(ata_dma_prd_count(0x1fffe, 512, 0x7000) == 2);
    assert(ata_dma_prd_count(0x10000, 65536, 0x7000) == 1);
    assert(ata_dma_prd_count(0x10000, 16 * 65536, 0x7000) == 16);
    assert(!ata_dma_prd_count(0x10002, 16 * 65536, 0x7000));
    assert(!ata_dma_prd_count(0x10001, 512, 0x7000));
    assert(!ata_dma_prd_count(0x10000, 511, 0x7000));
    assert(!ata_dma_prd_count(0x10000, 0, 0x7000));
    assert(!ata_dma_prd_count(0x10000, 0xffffffffu, 0x7000));
    assert(ata_dma_prd_count(0xfffffe00u, 512, 0x7000) == 1);
    assert(!ata_dma_prd_count(0xfffffe00u, 514, 0x7000));
    assert(ata_dma_prd_count(0x10000, 512, 0xfff8) == 1);
    assert(!ata_dma_prd_count(0x10000, 512, 0xfffc));
    assert(!ata_dma_prd_count(0x1fffe, 512, 0xfff8));
    assert(!ata_dma_prd_count(0x10000, 512, 0x7002));
    assert(!ata_dma_prd_count(0x7000, 512, 0x7000));
    assert(!ata_dma_prd_count(0x6ffe, 512, 0x7000));
    assert(ata_dma_prd_count(0x7008, 512, 0x7000) == 1);
    assert(ata_dma_prd_count(0x10000, 512, 0xfffffff8u) == 1);
    assert(!ata_dma_prd_count(0x10000, 512, 0xfffffffcu));
    for (unsigned int cmd = 0; cmd < 256; cmd++)
        for (unsigned int status = 0; status < 256; status++)
            assert(ata_bmdma_idle(cmd, status) ==
                   (!(cmd & 1) && !(status & 1)));
    for (unsigned int flags = 0; flags < 256; flags++)
        for (unsigned int cmd = 0; cmd < 256; cmd++)
            for (unsigned int status = 0; status < 256; status++)
                assert(ata_bmdma_guest_preflight(cmd, status, flags) ==
                       (((cmd | status) & 1) ? -2 :
                        ((flags & 0x20) ? -1 : 0)));
    assert(ata_bmdma_base_valid(0xc000));
    assert(ata_bmdma_base_valid(0xfff0));
    assert(!ata_bmdma_base_valid(0));
    assert(!ata_bmdma_base_valid(0xfff8));
    assert(!ata_bmdma_base_valid(0x10000));
    assert(!ata_bmdma_base_valid(0xc004));
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix='seabios-ata-prd-') as tmp:
    work = Path(tmp)
    (work / 'test.c').write_text(program)
    subprocess.run(['cc', '-std=gnu99', '-Wall', '-Wextra', '-Werror',
                    str(work / 'test.c'), '-o', str(work / 'test')], check=True)
    subprocess.run([str(work / 'test')], check=True)
print('ATA DMA descriptor preflight boundary checks passed')
