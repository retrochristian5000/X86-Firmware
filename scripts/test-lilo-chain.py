#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Boot a synthetic chainloader with and without BIOS drive swapping."""
import argparse
from pathlib import Path
import struct
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bios", required=True, type=Path)
parser.add_argument("--qemu", default="qemu-system-i386")
args = parser.parse_args()
sources = Path(__file__).resolve().parent

with tempfile.TemporaryDirectory(prefix="seabios-lilo-chain-") as tmp:
    root = Path(tmp)

    def assemble(name, address, **symbols):
        obj = root / "probe.o"
        binary = root / "probe.bin"
        defines = [f"--defsym={key}={value}" for key, value in symbols.items()]
        subprocess.run(["as", "--32", *defines, "-o", str(obj),
                        str(sources / name)], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext", address,
                        "--oformat", "binary", "-o", str(binary), str(obj)],
                       check=True)
        data = binary.read_bytes()
        assert len(data) == 512 and data[-2:] == b"\x55\xaa"
        return data

    markers = (0xa1a1, 0xb2b2)
    for swap in (0, 1):
        mbr = assemble("test-lilo-chain-mbr.S", "0x600",
                       swap_drives=swap, expected_marker=markers[swap])
        cmd = [args.qemu, "-M", "pc,accel=tcg", "-m", "32", "-smp", "1",
               "-nodefaults", "-display", "none", "-monitor", "none",
               "-serial", "none", "-no-reboot", "-bios",
               str(args.bios.resolve(strict=True)),
               "-device", "isa-debug-exit,iobase=0xf4,iosize=1"]
        for unit in (0, 1):
            disk = root / f"disk{unit}.img"
            vbr = assemble("test-lilo-chain-vbr.S", "0x7c00",
                           expected_marker=markers[unit])
            with disk.open("wb") as image:
                image.write(mbr)
                image.truncate(64 * 16 * 63 * 512)
                image.seek(63 * 512)
                image.write(vbr)
                image.write(struct.pack("<H", markers[unit]) * 256)
            cmd += ["-drive", f"if=none,id=d{unit},format=raw,snapshot=on,file={disk}",
                    "-device", f"ide-hd,drive=d{unit},bus=ide.0,unit={unit},"
                               "cyls=64,heads=16,secs=63,bios-chs-trans=none,"
                               f"lcyls=64,lheads=16,lsecs=63,bootindex={unit + 1}"]
        result = subprocess.run(cmd, timeout=60, capture_output=True)
        if result.returncode != 33:
            raise SystemExit(f"Chain probe (swap={swap}) failed: "
                             f"{result.returncode}: {result.stderr!r}")
print("LILO-style same-disk and swapped-disk chainloading passed")
