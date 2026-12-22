#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Boot a read-only PATA discovery probe against the built ROM."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bios", type=Path, required=True)
parser.add_argument("--qemu", default="qemu-system-i386")
args = parser.parse_args()
bios = args.bios.resolve(strict=True)
source = Path(__file__).resolve().parents[1] / "tests/int13-ami-pata-test.asm"
with tempfile.TemporaryDirectory(prefix="seabios-ami-pata-") as tmp:
    root = Path(tmp)
    boot = root / "boot.bin"
    subprocess.run(["nasm", "-f", "bin", str(source), "-o", str(boot)], check=True)
    image = boot.read_bytes()
    # Boot sector plus two sectors of checks, loaded by the boot sector.
    assert len(image) == 1536 and image[510:512] == b"\x55\xaa"
    images = [root / f"disk{i}.img" for i in range(3)]
    for i, image in enumerate(images):
        with image.open("wb") as stream:
            if i == 0:
                stream.write(boot.read_bytes())
            stream.truncate(16 * 1024 * 1024)
    cmd = [args.qemu, "-machine", "pc,accel=tcg", "-bios", str(bios),
           "-m", "32M", "-smp", "1", "-display", "none", "-vga", "none",
           "-serial", "none", "-monitor", "none", "-nic", "none",
           "-no-reboot", "-boot", "c",
           "-device", "isa-debug-exit,iobase=0xf4,iosize=4"]
    for i, image in enumerate(images):
        cmd.extend(["-drive", f"file={image},format=raw,if=ide,index={i},snapshot=on"])
    cmd.extend(["-drive", "if=ide,index=3,media=cdrom,readonly=on"])
    result = subprocess.run(cmd, capture_output=True, timeout=30)
    if result.returncode != 33:
        raise SystemExit(f"PATA probe failed: exit={result.returncode}, {result.stderr!r}")
print("PATA/ATAPI drive pointers, ports, IRQs and EDD path checksums passed")
