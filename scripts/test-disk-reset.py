#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Boot a floppy and check IBM-compatible combined and alternate disk reset."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", type=Path)
parser.add_argument("--bios", type=Path)
args = parser.parse_args()
if bool(args.qemu) != bool(args.bios):
    parser.error("provide --qemu and --bios together")
with tempfile.TemporaryDirectory(prefix="seabios-disk-reset-") as tmp:
    work = Path(tmp)
    for present in (0, 1):
        obj = work / "boot.o"
        disk = work / "fd.img"
        hdd = work / "hd.img"
        subprocess.run(["as", "--32", f"--defsym=HAVE_HD={present}",
                        "-o", str(obj), str(Path(__file__).with_suffix(".S"))],
                       check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(disk), str(obj)], check=True)
        assert disk.stat().st_size == 512 and disk.read_bytes()[-2:] == b"\x55\xaa"
        with disk.open("r+b") as f:
            f.truncate(1440 * 1024)
            f.seek(512)
            f.write(b"\x5a\xa5")
        with hdd.open("wb") as f:
            f.truncate(16 * 16 * 63 * 512)
        if not args.qemu:
            continue
        for machine in ("pc,chipset-controllers=on", "pc-vs440fx"):
            log = work / "bios.log"
            cmd = [str(args.qemu.resolve()), "-M", machine, "-m", "32",
                   "-accel", "tcg", "-nodefaults", "-vga", "none",
                   "-display", "none", "-serial", "none", "-monitor", "none",
                   "-no-reboot", "-bios", str(args.bios.resolve()), "-boot", "a",
                   "-drive", f"if=floppy,format=raw,readonly=on,file={disk}",
                   "-debugcon", f"file:{log}", "-global", "isa-debugcon.iobase=0x402",
                   "-device", "isa-debug-exit,iobase=0xf4,iosize=1"]
            if present:
                cmd += ["-drive", f"if=none,id=hd,format=raw,snapshot=on,file={hdd}",
                        "-device", "ide-hd,drive=hd,bus=ide.0,unit=0"]
            result = subprocess.run(cmd, timeout=60)
            if result.returncode != 33:
                raise SystemExit(f"{machine} HDD={present}: exit {result.returncode}: "
                                 f"{log.read_text(errors='replace')[-6000:]}")
            print(f"{machine} HDD={present}: AH=00h/0Dh and floppy recovery passed")
