#!/usr/bin/env python3
"""Non-destructive tests: never open a real device."""
import importlib.util
import io
import pathlib
import struct
import subprocess
import sys
from unittest.mock import patch
import tempfile
import zlib

root = pathlib.Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, root / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


writer = load("writer", "scripts/write-grub-media.py")
gpt = load("gpt", "scripts/build-grub-usb-gpt.py")
with tempfile.TemporaryDirectory() as temporary:
    esp = pathlib.Path(temporary) / "esp.img"
    src = pathlib.Path(temporary) / "disk.img"
    with esp.open("wb") as f:
        f.truncate(64 * 1024 * 1024)
        boot = bytearray(512)
        struct.pack_into("<H", boot, 11, 512)
        struct.pack_into("<III", boot, 28, 2048, 131072, 1024)
        boot[510:] = b"\x55\xaa"
        f.write(boot)
    gpt.make_disk(esp, src)
    original = src.read_bytes()
    # A same-size device has one complete write; a larger USB device
    # relocates the backup GPT to the actual final LBA.
    for size in (len(original), len(original) + 4 * 1024 * 1024):
        plan = writer.usb_write_plan(original, size)
        disk = io.BytesIO(bytes(size))
        writer.apply_plan(disk, plan)
        writer.verify_plan(disk, plan)
        actual = disk.getvalue()
        blocks = size // 512
        primary, table = writer.checked_header(actual, 1, blocks-1, 2)
        backup, back_table = writer.checked_header(actual, blocks-1, 1, blocks-33)
        assert table == back_table
        assert struct.unpack_from("<I", actual, 458)[0] == blocks-1
        assert struct.unpack_from("<Q", primary, 48)[0] == blocks-34
        assert actual[2048*512:133120*512] == esp.read_bytes()
        if size != len(original):
            assert actual[len(original)-512:len(original)] == bytes(512)
        # Any readback mismatch is a hard failure.
        disk.seek(2048*512)
        disk.write(b"bad")
        try:
            writer.verify_plan(disk, plan)
            raise AssertionError("accepted wrong USB readback")
        except ValueError:
            pass
    for bad, size in ((original, len(original)-512),
                      (original, len(original)+1),
                      (original[:512]+b"bad"+original[515:], len(original))):
        try:
            writer.usb_write_plan(bad, size)
            raise AssertionError("accepted invalid USB geometry")
        except ValueError:
            pass

row = {"type":"disk", "tran":"usb", "ro":False, "log-sec":512,
       "size":128*1024*1024, "mountpoints":[None]}
assert writer.linux_usb(row)
for bad in ({"tran":"sata"}, {"type":"part"}, {"ro":True}, {"log-sec":4096},
            {"mountpoints":["/"]}, {"mountpoints":None},
            {"children":[{"type":"part","mountpoints":["/mnt"]}]},
            {"children":[{"type":"crypt","mountpoints":[None]}]}):
    assert not writer.linux_usb(dict(row, **bad))
mac = {"Whole":True, "Internal":False, "BusProtocol":"USB", "DeviceBlockSize":512,
       "Writable":True, "TotalSize":128*1024*1024}
assert writer.darwin_usb(mac)
for bad in ({"Whole":False}, {"Internal":True}, {"BusProtocol":"PCI"},
            {"DeviceBlockSize":4096}, {"Writable":False}, {"TotalSize":0}):
    assert not writer.darwin_usb(dict(mac, **bad))
# Optical route uses the selected native burner and requests verification,
# never erase or filesystem conversion. The subprocess is mocked.
commands = []
listing = b"IOService:/USB/OpticalDrive\n"
with patch.object(writer.sys, "platform", "darwin"), \
     patch.object(writer, "verify_iso"), \
     patch.object(writer, "capture", return_value=listing), \
     patch.object(writer, "confirm") as confirmation, \
     patch.object(writer, "run", side_effect=lambda *args: commands.append(args)):
    writer.burn_iso(pathlib.Path("test.iso"), "IOService:/USB/OpticalDrive")
    confirmation.assert_called_once_with("BURN IOService:/USB/OpticalDrive")
assert commands[0][:3] == ("/usr/bin/hdiutil", "burn", "test.iso")
assert "-verifyburn" in commands[0] and "-nosynthesize" in commands[0]
assert "-erase" not in commands[0] and "-fullerase" not in commands[0]
with patch.object(writer.sys, "platform", "darwin"), \
     patch.object(writer, "verify_iso"), \
     patch.object(writer, "capture", return_value=listing), \
     patch.object(writer, "run") as forbidden:
    try:
        writer.burn_iso(pathlib.Path("test.iso"), "/dev/disk0")
        raise AssertionError("accepted unlisted optical drive")
    except ValueError:
        pass
    forbidden.assert_not_called()
result = subprocess.run([sys.executable, str(root / "scripts/write-grub-media.py"),
                         "usb", "/dev/null", "/dev/sda"], input="", text=True,
                        capture_output=True)
assert result.returncode and "interactive terminal" in result.stderr
print("Physical media safety: GPT resize, readback, device rejection, optical route and TTY checks passed")
