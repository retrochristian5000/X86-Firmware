#!/usr/bin/env python3
"""Run Cirrus palette transition tests with an explicitly built VGA ROM."""
# SPDX-License-Identifier: LGPL-3.0-or-later

import argparse
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qemu", required=True, type=Path)
    parser.add_argument("--bios", required=True, type=Path)
    parser.add_argument("--vgabios", required=True, type=Path)
    parser.add_argument("--assembler", default="as")
    parser.add_argument("--linker", default="ld")
    parser.add_argument("--dac-state", action="store_true",
                        help="test INT 10h DAC state save/restore instead")
    parser.add_argument("--legacy-handoff", action="store_true",
                        help="test SVGA to VGA text handoff")
    parser.add_argument("--model", default="gd5446b-pci")
    args = parser.parse_args()
    if args.dac_state and args.legacy_handoff:
        parser.error("select only one test")
    source = (Path(__file__).with_name("test-cirrus-vga-handoff.S")
              if args.legacy_handoff else
              Path(__file__).with_name("test-cirrus-dac-state.S")
              if args.dac_state else Path(__file__).with_suffix(".S")).resolve()

    with tempfile.TemporaryDirectory(prefix="cirrus-palette-test-") as tmp:
        obj = Path(tmp) / "test.o"
        disk = Path(tmp) / "test.img"
        subprocess.run([args.assembler, "--32", "-o", str(obj), str(source)],
                       check=True, timeout=30)
        subprocess.run([args.linker, "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(disk), str(obj)],
                       check=True, timeout=30)
        sector = disk.read_bytes()
        if len(sector) != 512 or sector[-2:] != b"\x55\xaa":
            raise SystemExit("Invalid Cirrus palette test boot sector")
        with disk.open("r+b") as image:
            image.truncate(2 * 1024 * 1024 if args.legacy_handoff
                           else 1440 * 1024)

        drive = "ide" if args.legacy_handoff else "floppy"
        boot = "c" if args.legacy_handoff else "a"
        access = "snapshot=on" if args.legacy_handoff else "readonly=on"
        rom = str(args.vgabios.resolve()).replace(",", ",,")
        result = subprocess.run(
            [str(args.qemu.resolve()), "-M", "pc", "-accel", "tcg",
             "-nodefaults", "-vga", "none",
             "-device", f"{args.model},romfile={rom}",
             "-bios", str(args.bios.resolve()), "-display", "none",
             "-serial", "none", "-monitor", "none", "-no-reboot",
             "-drive", f"if={drive},format=raw,{access},file={disk}",
             "-boot", boot, "-device", "isa-debug-exit,iobase=0xf4,iosize=1"],
            check=False, timeout=60,
        )
    if result.returncode == 0x21:
        if args.legacy_handoff:
            print(f"{args.model} legacy VGA palette handoff passed")
            return 0
        print("GD5446B DAC state test passed" if args.dac_state else
              "GD5446B palette, DDC2B and legacy VGA switchback tests passed")
        return 0
    failures = {0x41: "hidden DAC mode", 0x43: "palette preservation",
                0x45: "grayscale summing", 0x47: "DDC2B EDID",
                0x49: "legacy VGA MMIO switchback",
                0x4b: "DAC state save/restore or cursor LUT isolation",
                0x4d: "legacy VGA text palette handoff"}
    raise SystemExit(f"Cirrus palette test failed: "
                     f"{failures.get(result.returncode, result.returncode)}")


if __name__ == "__main__":
    raise SystemExit(main())
