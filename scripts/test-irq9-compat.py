#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check IBM IRQ9 compatibility entry bytes and boot a real SCI probe."""
import argparse
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--qemu", type=Path)
parser.add_argument("--bios", type=Path)
args = parser.parse_args()
if bool(args.qemu) != bool(args.bios):
    parser.error("provide --qemu and --bios together")

post = (root / "src/post.c").read_text()
assert "SET_IVT(BIOS_HWIRQ0_VECTOR + 2, FUNC16(entry_irq2_compat));" in post
assert "SET_IVT(BIOS_HWIRQ8_VECTOR + 1, FUNC16(entry_irq9_compat));" in post
asm = (root / "src/romlayout.S").read_text()
start = asm.index("entry_irq9_compat:")
end = asm.index("        // int 18/19", start)

with tempfile.TemporaryDirectory(prefix="seabios-irq9-") as tmp:
    work = Path(tmp)
    entry = work / "entry.S"
    obj = work / "entry.o"
    raw = work / "entry.bin"
    entry.write_text(".code16\n.text\n" + asm[start:end])
    subprocess.run(["as", "--32", "-o", str(obj), str(entry)], check=True)
    subprocess.run(["objcopy", "-O", "binary", "-j", ".text",
                    str(obj), str(raw)], check=True)
    # PUSH AX; MOV AL,61h; OUT A0h,AL; POP AX; INT 0Ah; IRET.
    assert raw.read_bytes() == bytes.fromhex("50 b0 61 e6 a0 58 cd 0a cf")
    disk = work / "boot.img"
    subprocess.run(["as", "--32", "-o", str(obj),
                    str(Path(__file__).with_suffix(".S"))], check=True)
    subprocess.run(["ld", "-m", "elf_i386", "-Ttext", "0x7c00",
                    "--oformat", "binary", "-o", str(disk), str(obj)], check=True)
    assert disk.stat().st_size == 512 and disk.read_bytes()[-2:] == b"\x55\xaa"
    print("IRQ9 specific EOI, legacy INT 0Ah entry bytes and boot fixture verified")
    if args.qemu:
        with disk.open("r+b") as f:
            f.truncate(1440 * 1024)
        log = work / "bios.log"
        cmd = [str(args.qemu.resolve()), "-M", "pc,chipset-controllers=on",
               "-m", "32", "-accel", "tcg", "-nodefaults", "-vga", "none",
               "-display", "none", "-serial", "none", "-monitor", "none",
               "-no-reboot", "-bios", str(args.bios.resolve()), "-boot", "a",
               "-drive", f"if=floppy,format=raw,readonly=on,file={disk}",
               "-debugcon", f"file:{log}", "-global", "isa-debugcon.iobase=0x402",
               "-device", "isa-debug-exit,iobase=0xf4,iosize=1"]
        result = subprocess.run(cmd, timeout=30)
        if result.returncode != 33:
            raise SystemExit(f"IRQ9 SCI probe exit={result.returncode}: "
                             f"{log.read_text(errors='replace')[-6000:]}")
        print("Real PM timer SCI forwarded to INT 0Ah; PIC EOI order passed")
