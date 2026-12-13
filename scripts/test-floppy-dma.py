#!/usr/bin/env python3
"""Test SeaBIOS floppy DMA cleanup on an isolated read-only image."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qemu", required=True, type=Path)
    parser.add_argument("--bios", required=True, type=Path)
    parser.add_argument("--assembler", default="as")
    parser.add_argument("--linker", default="ld")
    args = parser.parse_args()
    source = Path(__file__).with_suffix(".S").resolve()

    with tempfile.TemporaryDirectory(prefix="floppy-dma-test-") as tmp:
        obj = Path(tmp) / "test.o"
        disk = Path(tmp) / "test.img"
        subprocess.run([args.assembler, "--32", "-o", str(obj), str(source)],
                       check=True, timeout=30)
        subprocess.run([args.linker, "-m", "elf_i386", "-Ttext", "0x7c00",
                        "--oformat", "binary", "-o", str(disk), str(obj)],
                       check=True, timeout=30)
        sector = disk.read_bytes()
        if len(sector) != 512 or sector[-2:] != b"\x55\xaa":
            raise SystemExit("Invalid floppy DMA test boot sector")
        with disk.open("r+b") as image:
            image.seek(512)
            image.write(b"\x5a\xa5")
            # 1.44 MiB: 18 sectors per track, two heads.
            image.seek(36 * 512)
            image.write(b"\xa5\x5a")
            image.truncate(1440 * 1024)

        for memory_mib in (16, 32):
            result = subprocess.run(
                [str(args.qemu.resolve()), "-M", "pc,chipset-controllers=on",
                 "-m", str(memory_mib),
                 "-accel", "tcg", "-nodefaults", "-vga", "none",
                 "-bios", str(args.bios.resolve()), "-display", "none",
                 "-serial", "none", "-monitor", "none", "-no-reboot",
                 "-drive", f"if=floppy,format=raw,readonly=on,file={disk}",
                 "-boot", "a", "-device", "isa-debug-exit,iobase=0xf4,iosize=1"],
                check=False, timeout=60,
            )
            if result.returncode != 0x21:
                raise SystemExit(f"Floppy DMA BIOS test failed ({memory_mib} MiB): "
                                 f"{result.returncode}")
            print(f"Floppy DMA BIOS tests passed ({memory_mib} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
