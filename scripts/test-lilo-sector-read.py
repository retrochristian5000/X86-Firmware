#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Compare real INT 13h CHS and EDD reads on a disposable IDE disk."""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bios", required=True, type=Path)
parser.add_argument("--qemu", default="qemu-system-i386")
args = parser.parse_args()
source = Path(__file__).with_suffix(".S").resolve()
with tempfile.TemporaryDirectory(prefix="seabios-lilo-sector-") as tmp:
    root = Path(tmp)
    obj = root / "probe.o"
    boot = root / "boot.bin"
    disk = root / "disk.img"
    subprocess.run(["as", "--32", "-o", str(obj), str(source)], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                    "--oformat", "binary", "-o", str(boot), str(obj)],
                   check=True)
    data = boot.read_bytes()
    assert len(data) == 512 and data[-2:] == b"\x55\xaa"
    with disk.open("wb") as image:
        image.write(data)
        image.truncate(64 * 16 * 63 * 512)
        for lba, value in ((62, 0xa162), (63, 0xa163),
                           (1007, 0xb107), (1008, 0xb108)):
            image.seek(lba * 512)
            image.write(struct.pack("<H", value) * 256)
    cmd = [args.qemu, "-M", "pc,accel=tcg", "-m", "32", "-smp", "1",
           "-nodefaults", "-display", "none", "-monitor", "none",
           "-serial", "none", "-no-reboot", "-bios",
           str(args.bios.resolve(strict=True)), "-boot", "c",
           "-drive", f"if=none,id=testdisk,format=raw,snapshot=on,file={disk}",
           "-device", "ide-hd,drive=testdisk,bus=ide.0,unit=0,"
                      "cyls=64,heads=16,secs=63,bios-chs-trans=none,"
                      "lcyls=64,lheads=16,lsecs=63",
           "-device", "isa-debug-exit,iobase=0xf4,iosize=1"]
    result = subprocess.run(cmd, timeout=60, capture_output=True)
    if result.returncode != 33:
        raise SystemExit(f"Sector probe failed: {result.returncode}: "
                         f"{result.stderr!r}")
print("CHS and EDD sector contents match across track and cylinder boundaries")
