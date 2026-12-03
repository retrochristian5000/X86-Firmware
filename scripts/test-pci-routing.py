#!/usr/bin/env python3
"""Run the PCI BIOS routing boot-sector regression against a built ROM."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qemu", required=True, type=Path)
    parser.add_argument("--bios", required=True, type=Path)
    parser.add_argument("--assembler", default="as",
                        help="GNU-compatible assembler for i386")
    parser.add_argument("--linker", default="ld",
                        help="GNU-compatible ELF linker for i386")
    tests = parser.add_mutually_exclusive_group()
    tests.add_argument("--pir-table", action="store_true",
                       help="test the published $PIR table and offset wrap")
    tests.add_argument("--vga-identity", action="store_true",
                       help="test PCI and resident VGA identity")
    parser.add_argument("--vga-model", choices=("gd5446-pci", "gd5446a-pci",
                                                "gd5446b-pci"),
                        help="select the PCI VGA identity test profile")
    args = parser.parse_args()
    if args.vga_model and not args.vga_identity:
        parser.error("--vga-model requires --vga-identity")
    vga_model = args.vga_model or "gd5446-pci"
    source = Path(__file__).with_name(
        "test-vga-identity.S" if args.vga_identity else
        "test-pir-table.S" if args.pir_table else "test-pci-routing.S"
    ).resolve()

    with tempfile.TemporaryDirectory(prefix="pci-routing-test-") as tmp:
        obj = Path(tmp) / "test.o"
        disk = Path(tmp) / "test.img"
        subprocess.run([args.assembler, "--32", "-o", str(obj), str(source)],
                       check=True, timeout=30)
        subprocess.run([args.linker, "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(disk), str(obj)],
                       check=True, timeout=30)
        sector = disk.read_bytes()
        if len(sector) != 512 or sector[-2:] != b"\x55\xaa":
            raise SystemExit("Invalid PCI test boot sector")
        with disk.open("r+b") as image:
            image.truncate(1440 * 1024)

        result = subprocess.run(
            [str(args.qemu.resolve()), "-M", "pc", "-accel", "tcg",
             "-nodefaults", "-vga", "none",
             "-device", (f"{vga_model},addr=0a,pci-legacy-decode=on"
                         if args.vga_identity else
                         "cirrus-vga-generic,addr=0a"),
             "-bios", str(args.bios.resolve()), "-display", "none",
             "-serial", "none", "-monitor", "none", "-no-reboot",
             "-drive", f"if=floppy,format=raw,readonly=on,file={disk}",
             "-boot", "a", "-device", "isa-debug-exit,iobase=0xf4,iosize=1"],
            check=False, timeout=60,
        )
    if result.returncode == 0x21:
        print("PCI VGA identity test passed" if args.vga_identity else
              "Published $PIR table test passed" if args.pir_table else
              "PCI BIOS real-mode and protected-mode routing tests passed")
        return 0
    failures = {0x41: "real-mode routing or BIOS32 discovery",
                0x43: "32-bit routing"}
    raise SystemExit(f"PCI BIOS test failed: "
                     f"{failures.get(result.returncode, result.returncode)}")


if __name__ == "__main__":
    raise SystemExit(main())
