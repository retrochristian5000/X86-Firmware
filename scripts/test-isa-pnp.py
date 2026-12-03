#!/usr/bin/env python3
"""Run the real-mode ISA PnP BIOS regression using an experimental ROM."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qemu", required=True, type=Path)
    parser.add_argument("--bios", required=True, type=Path,
                        help="SeaBIOS with CONFIG_PNPBIOS_RUNTIME=y")
    parser.add_argument("--assembler", default="as")
    parser.add_argument("--linker", default="ld")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent

    for acpi, name, extra, aliases in (
        ("off", "test-isa-pnp.S", [], False),
        ("off", "test-isa-pnp.S", [], True),
        ("on", "test-pnp-acpi.S", [], False),
        ("off", "test-configmg.S",
         ["-device", "gd5446b-pci,addr=0a,pci-legacy-decode=on"], False),
    ):
        run_case(args, base / name, acpi, extra, aliases)
    return 0


def run_case(args, source, acpi, extra, aliases):
    with tempfile.TemporaryDirectory(prefix="isa-pnp-test-") as tmp:
        obj = Path(tmp) / "test.o"
        disk = Path(tmp) / "test.img"
        defines = ["--defsym", "PIC_ALIASES=1"] if aliases else []
        subprocess.run([args.assembler, "--32", *defines, "-o", str(obj), str(source)],
                       check=True, timeout=30)
        subprocess.run([args.linker, "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(disk), str(obj)],
                       check=True, timeout=30)
        sector = disk.read_bytes()
        if len(sector) != 512 or sector[-2:] != b"\x55\xaa":
            raise SystemExit("Invalid ISA PnP test boot sector")
        with disk.open("r+b") as image:
            image.truncate(1440 * 1024)

        result = subprocess.run(
            [str(args.qemu.resolve()), "-M", f"pc,acpi={acpi},chipset-controllers={'on' if aliases else 'off'}", "-accel", "tcg",
             "-nodefaults", "-vga", "none", *extra,
             "-bios", str(args.bios.resolve()), "-display", "none",
             "-serial", "none", "-monitor", "none", "-no-reboot",
             "-drive", f"if=floppy,format=raw,readonly=on,file={disk}",
             "-boot", "a", "-device", "isa-debug-exit,iobase=0xf4,iosize=1"],
            check=False, timeout=60,
        )
    if result.returncode == 0x21:
        print(f"{source.name} passed (ACPI {acpi}, PIC aliases {aliases})")
        return
    raise SystemExit(f"{source.name} failed (ACPI {acpi}): "
                     f"{result.returncode}")


if __name__ == "__main__":
    raise SystemExit(main())
