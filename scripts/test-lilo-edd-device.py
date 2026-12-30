#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise LILO-style EDD metadata and actual read on PATA and AHCI."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--bios", type=Path, required=True)
parser.add_argument("--qemu", default="qemu-system-i386")
parser.add_argument("--assemble-only", action="store_true")
args=parser.parse_args()
source=Path(__file__).with_suffix(".S").resolve()
with tempfile.TemporaryDirectory(prefix="lilo-edd-device-") as tmp:
    root=Path(tmp)
    for machine, dpte in (("pc",1),("q35",0)):
        obj, boot, disk = (root/p for p in ("probe.o","boot.bin","disk.img"))
        subprocess.run(["as","--32",f"--defsym=EXPECT_DPTE={dpte}","-o",str(obj),str(source)],check=True)
        subprocess.run(["ld","-m","elf_i386","-Ttext","0x7c00","--oformat","binary","-o",str(boot),str(obj)],check=True)
        data=boot.read_bytes()
        assert len(data)==512 and data[510:]==b"\x55\xaa"
        if args.assemble_only:
            continue
        with disk.open("wb") as image:
            image.write(data+b"\x34\x12")
            image.truncate(32768*512)
        result=subprocess.run([args.qemu,"-M",machine+",accel=tcg","-m","32",
            "-nodefaults","-display","none","-monitor","none","-serial","none",
            "-no-reboot","-bios",str(args.bios.resolve(strict=True)),
            "-device","isa-debug-exit,iobase=0xf4,iosize=1",
            "-drive",f"if=none,id=disk,format=raw,snapshot=on,file={disk}",
            "-device","ide-hd,bus=ide.0,drive=disk,bootindex=1"],
            capture_output=True,timeout=60)
        assert result.returncode==33, (machine,result.returncode,result.stderr)
print("LILO EDD PATA and AHCI boot-sector probes " + ("assembled" if args.assemble_only else "passed"))
