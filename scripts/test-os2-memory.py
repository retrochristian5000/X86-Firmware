#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Boot read-only synthetic probes of the OS/2 memory reporting option."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bios", required=True, type=Path)
parser.add_argument("--qemu", default="qemu-system-i386")
args = parser.parse_args()
source = Path(__file__).with_suffix(".S").resolve()
with tempfile.TemporaryDirectory(prefix="seabios-os2-memory-") as tmp:
    for mode in (0, 1):
        obj = Path(tmp) / "test.o"
        disk = Path(tmp) / "test.img"
        subprocess.run(["as", "--32", "--defsym", f"OS2_MODE={mode}",
                        "-o", str(obj), str(source)], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(disk), str(obj)],
                       check=True)
        assert len(disk.read_bytes()) == 512
        with disk.open("r+b") as image:
            image.truncate(1440 * 1024)
        cmd = [args.qemu, "-M", "pc", "-m", "128", "-accel", "tcg",
               "-nodefaults", "-display", "none", "-monitor", "none",
               "-serial", "none", "-no-reboot", "-bios",
               str(args.bios.resolve()), "-boot", "a",
               "-drive", f"if=floppy,format=raw,readonly=on,file={disk}",
               "-device", "isa-debug-exit,iobase=0xf4,iosize=1"]
        if mode:
            cmd.extend(["-fw_cfg",
                        "name=opt/org.seabios/os2-legacy-memory,string=1"])
        result = subprocess.run(cmd, timeout=60, check=False)
        if result.returncode != 33:
            raise SystemExit(f"OS/2 memory mode {mode}: exit {result.returncode}")
print("OS/2 memory query boot probes passed")
