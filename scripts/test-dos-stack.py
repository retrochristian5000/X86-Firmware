#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise DOS-style real-mode interrupt stacks in an actual BIOS ROM."""

import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", default="qemu-system-i386")
parser.add_argument("--bios", type=Path, required=True)
parser.add_argument("--data-dir", type=Path)
parser.add_argument("--vga", choices=("none", "std", "cirrus"), default="none")
parser.add_argument("--vgabios", type=Path, help="explicit VGA option ROM")
args = parser.parse_args()
if args.vgabios and args.vga == "none":
    parser.error("--vgabios requires --vga std or cirrus")
bios = args.bios.resolve(strict=True)
vgabios = args.vgabios.resolve(strict=True) if args.vgabios else None
source = Path(__file__).with_suffix(".asm")


def fail(label, reason, log):
    # Bound the diagnostic output while retaining the final POST messages.
    tail = b""
    if log.exists():
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 8192))
            tail = stream.read()
    raise SystemExit(f"{label}: BIOS stack probe failed: {reason}\n"
                     f"SeaBIOS debug tail:\n{tail.decode(errors='replace')}")


with tempfile.TemporaryDirectory(prefix="seabios-dos-stack-") as temp:
    directory = Path(temp)
    sector = directory / "boot.bin"
    subprocess.run(["nasm", "-f", "bin", str(source), "-o", str(sector)],
                   check=True)
    boot = sector.read_bytes()
    assert len(boot) == 512 and boot[-2:] == b"\x55\xaa"
    image = directory / "disk.img"
    with image.open("wb") as disk:
        disk.write(boot)
        disk.write(b"\xcd\xab")
        disk.truncate(1440 * 1024)

    for interface, order in (("floppy", "a"), ("ide", "c")):
        label = f"{interface}/{args.vga}"
        log = directory / f"{interface}-firmware.log"
        command = [
            args.qemu, "-bios", str(bios), "-machine", "pc,accel=tcg",
            "-m", "32M", "-smp", "1", "-display", "none",
            "-vga", "none" if vgabios else args.vga,
            "-serial", "none", "-monitor", "none", "-net", "none",
            "-no-reboot", "-debugcon", "stdio", "-device",
            "isa-debug-exit,iobase=0xf4,iosize=4",
            "-chardev", f"file,id=firmwaredebug,path={log}",
            "-device", "isa-debugcon,iobase=0x402,chardev=firmwaredebug",
            "-drive", f"file={image},format=raw,if={interface},snapshot=on",
            "-boot", order,
        ]
        if vgabios:
            device = {"std": "VGA", "cirrus": "cirrus-vga"}[args.vga]
            command.extend(["-device", f"{device},romfile={vgabios}"])
        if args.data_dir:
            command.extend(["-L", str(args.data_dir.resolve())])
        try:
            result = subprocess.run(command, capture_output=True, timeout=20)
        except subprocess.TimeoutExpired as exc:
            fail(label, f"timeout after {exc.timeout}s, "
                        f"debug={exc.stdout!r}, stderr={exc.stderr!r}", log)
        if result.returncode != 33 or result.stdout != b"P":
            fail(label, f"exit={result.returncode}, debug={result.stdout!r}, "
                        f"stderr={result.stderr!r}", log)
        print(f"{label}: DOS-style stack and E820 checks passed")
