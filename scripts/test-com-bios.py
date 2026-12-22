#!/usr/bin/env python3
"""Run a real flat COM image against BIOS interrupts in a minimal test loader.

No DOS kernel or DOS interrupt services are implemented or assumed.
"""
# SPDX-License-Identifier: LGPL-3.0-or-later

import argparse
from pathlib import Path
import subprocess
import tempfile


def assemble(src, output, origin, definitions=()):
    obj = output.with_suffix(".o")
    subprocess.run(["as", "--32", *definitions, "-o", str(obj), str(src)],
                   check=True, timeout=30)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext", origin, "--oformat",
                    "binary", "-o", str(output), str(obj)],
                   check=True, timeout=30)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", type=Path)
parser.add_argument("--bios", type=Path)
parser.add_argument("--vgabios", type=Path)
parser.add_argument("--model", default="VGA")
parser.add_argument("--assemble-only", action="store_true")
args = parser.parse_args()
if not args.assemble_only and not all((args.qemu, args.bios, args.vgabios)):
    parser.error("--qemu, --bios and --vgabios are required for runtime tests")

source = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix="seabios-com-") as temp:
    work = Path(temp)
    payload = work / "probe.com"
    assemble(source / "test-com-bios.S", payload, "0x100")
    program = payload.read_bytes()
    assert 0 < len(program) <= 3 * 512, "COM image exceeds loader's three sectors"
    for segment in (0x2000, 0x3000):
        boot = work / "boot.bin"
        assemble(source / "test-com-bios-loader.S", boot, "0x7c00",
                 ("--defsym", f"COM_SEG={segment}"))
        sector = boot.read_bytes()
        assert len(sector) == 512 and sector[-2:] == b"\x55\xaa"
        disk = work / "disk.img"
        with disk.open("wb") as stream:
            stream.write(sector)
            stream.write(program.ljust(3 * 512, b"\0"))
            stream.write(b"\xcd\xab")
            stream.truncate(2 * 1024 * 1024)
        if args.assemble_only:
            print(f"COM image and PSP loader for {segment:04x}:0100 assembled")
            continue

        log = work / "firmware.log"
        log.write_bytes(b"")
        try:
            result = subprocess.run(
                [str(args.qemu.resolve()), "-M", "pc,accel=tcg",
                 "-m", "32M", "-nodefaults", "-vga", "none",
                 "-device", f"{args.model},romfile={args.vgabios.resolve()}",
                 "-bios", str(args.bios.resolve()), "-display", "none",
                 "-serial", "none", "-monitor", "none", "-no-reboot",
                 "-debugcon", "stdio", "-device", "isa-debug-exit,iobase=0xf4,iosize=1",
                 "-chardev", f"file,id=firmwaredebug,path={log}",
                 "-device", "isa-debugcon,iobase=0x402,chardev=firmwaredebug",
                 "-drive", f"if=ide,format=raw,snapshot=on,file={disk}",
                 "-boot", "c"], capture_output=True, timeout=30, check=False)
        except subprocess.TimeoutExpired as exc:
            raise SystemExit(
                f"{args.model} COM {segment:04x}:0100 timed out: {exc.stdout!r}\n"
                f"{log.read_bytes()[-4096:].decode(errors='replace')}") from exc
        if result.returncode != 33 or result.stdout != b"P":
            reasons = {b"L": "loader/PSP return", b"V": "video",
                       b"K": "keyboard", b"T": "clock/memory size",
                       b"D": "disk buffer", b"M": "E820 buffer"}
            raise SystemExit(
                f"{args.model} COM {segment:04x}:0100 failed "
                f"{reasons.get(result.stdout, result.stdout)!r}: "
                f"exit={result.returncode}, stderr={result.stderr!r}\n"
                f"{log.read_bytes()[-4096:].decode(errors='replace')}")
        print(f"{args.model} COM {segment:04x}:0100 BIOS calls and PSP return passed")
