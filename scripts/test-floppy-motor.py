#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise BIOS motor bookkeeping and timer shutdown."""
from pathlib import Path
import shutil
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/hw/floppy.c").read_text()
defines = "\n".join(line for line in src.splitlines()
                    if line.startswith("#define FLOPPY_DOR_"))
helpers = src[src.index("static inline u8\nfloppy_dor_read"):
              src.index("static void\nfloppy_disable_controller")]
tick = src[src.index("void\nfloppy_tick(void)"):]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
#define CONFIG_FLOPPY 1
#define PORT_FD_DOR 0x3f2
static u8 FloppyDOR, hardware, floppy_motor_status, floppy_motor_counter;
#define GET_LOW(x) (x)
#define SET_LOW(x, v) ((x) = (v))
#define GET_BDA(x) (x)
#define SET_BDA(x, v) ((x) = (v))
static unsigned writes;
static void outb(u8 val, unsigned port)
{
    assert(port == PORT_FD_DOR);
    hardware = val;
    writes++;
}
"""
checks = r"""
int main(void)
{
    for (unsigned motors = 0; motors < 16; motors++) {
        for (unsigned drive = 0; drive < 4; drive++) {
            for (unsigned flags = 0; flags < 4; flags++) {
                floppy_motor_status = (flags << 6) | 0x3f;
                floppy_dor_write((motors << 4) | 0x0c | drive);
                assert(hardware == FloppyDOR);
                assert(floppy_motor_status ==
                       ((flags << 6) | (drive << 4) | motors));
                floppy_motor_counter = 2;
                unsigned before = writes;
                floppy_tick();
                assert(floppy_motor_counter == 1 && writes == before);
                floppy_tick();
                assert(floppy_motor_counter == 0 && writes == before + 1);
                assert(hardware == (0x0c | drive));
                assert(floppy_motor_status == ((flags << 6) | (drive << 4)));
                floppy_tick();
                assert(writes == before + 1);
            }
        }
    }
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-floppy-motor-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(defines + "\n" + stub + helpers + tick + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("Floppy motor: 256 deterministic DOR/BDA and timeout cases passed")
