#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Compare CHS/EDD reads and volume IDs on disposable IDE disks."""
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
    identities = (0x11223344, 0x55667788)
    cylinders = (64, 80)
    sectors = tuple(c * 16 * 63 for c in cylinders)
    for selected in (0, 1):
        other = 1 - selected
        symbols = {"expected_boot_id": identities[selected],
                   "expected_boot_sectors": sectors[selected],
                   "other_id": identities[other],
                   "other_sectors": sectors[other]}
        defines = [f"--defsym={k}={v}" for k, v in symbols.items()]
        subprocess.run(["as", "--32", *defines, "-o", str(obj), str(source)],
                       check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(boot), str(obj)],
                       check=True)
        data = boot.read_bytes()
        assert len(data) == 512 and data[-2:] == b"\x55\xaa"
        cmd = [args.qemu, "-M", "pc,accel=tcg", "-m", "32", "-smp", "1",
               "-nodefaults", "-display", "none", "-monitor", "none",
               "-serial", "none", "-no-reboot", "-bios",
               str(args.bios.resolve(strict=True)),
               "-device", "isa-debug-exit,iobase=0xf4,iosize=1"]
        for unit in (0, 1):
            disk = root / f"disk{unit}.img"
            sector = bytearray(data)
            struct.pack_into("<I", sector, 0x1b8, identities[unit])
            with disk.open("wb") as image:
                image.write(sector)
                image.truncate(sectors[unit] * 512)
                for lba, value in ((62, 0xa162), (63, 0xa163),
                                   (1007, 0xb107), (1008, 0xb108)):
                    image.seek(lba * 512)
                    image.write(struct.pack("<H", value) * 256)
            cyl = cylinders[unit]
            cmd += ["-drive", f"if=none,id=d{unit},format=raw,snapshot=on,file={disk}",
                    "-device", f"ide-hd,drive=d{unit},bus=ide.0,unit={unit},"
                               f"cyls={cyl},heads=16,secs=63,bios-chs-trans=none,"
                               f"lcyls={cyl},lheads=16,lsecs=63,"
                               f"bootindex={1 if unit == selected else 2}"]
        result = subprocess.run(cmd, timeout=60, capture_output=True)
        if result.returncode != 33:
            raise SystemExit(f"Sector probe (boot unit {selected}) failed: "
                             f"{result.returncode}: {result.stderr!r}")
print("CHS/EDD sector contents, MBR volume IDs and capacities match in both boot orders")
