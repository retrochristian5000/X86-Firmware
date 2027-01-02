#!/usr/bin/env python3
"""Interactive, explicit physical-media delivery for generated boot images."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import struct
import subprocess
import sys
import uuid
import zlib

SECTOR = 512
TABLE_SIZE = 128 * 128
TABLE_SECTORS = TABLE_SIZE // SECTOR
EFI_TYPE = uuid.UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b").bytes_le


def require(condition, message):
    if not condition:
        raise ValueError(message)


def capture(*cmd):
    return subprocess.check_output(cmd, stderr=subprocess.STDOUT)


def run(*cmd):
    subprocess.run(cmd, check=True)


def linux_devices():
    return json.loads(capture("lsblk", "--json", "--bytes", "--paths",
                              "--output", "PATH,TYPE,TRAN,RO,SIZE,LOG-SEC,MODEL,SERIAL,"
                              "MOUNTPOINTS,MAJ:MIN"))["blockdevices"]


def inactive(node):
    # Unknown mount state or a dm/RAID/crypt child is not safe to write.
    points = node.get("mountpoints")
    return (isinstance(points, list) and not any(points)
            and all(c.get("type") == "part" and inactive(c)
                    for c in node.get("children", [])))


def linux_usb(row):
    return (row.get("type") == "disk" and row.get("tran") == "usb"
            and row.get("ro") in (False, 0, "0")
            and row.get("log-sec") == SECTOR and inactive(row)
            and isinstance(row.get("size"), int) and row["size"] > 0)


def darwin_external():
    return plistlib.loads(capture("/usr/sbin/diskutil", "list", "-plist",
                                 "external", "physical"))["WholeDisks"]


def darwin_usb(info):
    return (info.get("Whole") is True and info.get("Internal") is False
            and info.get("BusProtocol") == "USB"
            and info.get("DeviceBlockSize") == SECTOR
            and info.get("Writable") is not False
            and info.get("ReadOnlyMedia") is not True
            and info.get("MediaReadOnly") is not True
            and (info.get("Writable") is True or
                 info.get("ReadOnlyMedia") is False or
                 info.get("MediaReadOnly") is False)
            and isinstance(info.get("TotalSize"), int) and info["TotalSize"] > 0)


def device_stat(path):
    st = os.lstat(path)
    require(stat.S_ISBLK(st.st_mode), "target is not a whole block device")
    return st.st_rdev


def usb_info(path):
    if sys.platform == "darwin":
        require(re.fullmatch(r"/dev/disk[0-9]+", path),
                "choose a whole external disk such as /dev/disk4")
        require(Path(path).name in darwin_external(), "not an external physical disk")
        info = plistlib.loads(capture("/usr/sbin/diskutil", "info", "-plist", path))
        require(darwin_usb(info), "not a writable 512-byte-sector external USB disk")
        return (device_stat(path), info["TotalSize"], info.get("MediaName"),
                info.get("DeviceTreePath"), info.get("DeviceIdentifier"))
    if sys.platform.startswith("linux"):
        require(re.fullmatch(r"/dev/sd[a-z]+", path), "choose a whole USB disk")
        row = next((r for r in linux_devices() if r.get("path") == path), None)
        require(row is not None and linux_usb(row),
                "not an idle, writable 512-byte-sector USB disk; unmount its volumes first")
        dev = device_stat(path)
        require(row.get("maj:min") == f"{os.major(dev)}:{os.minor(dev)}",
                "device identity changed")
        return (dev, row["size"], row.get("model"), row.get("serial"), row.get("path"))
    raise ValueError("physical USB writing is supported on macOS and Linux")


def choose_usb():
    if sys.platform == "darwin":
        for name in darwin_external():
            path = "/dev/" + name
            try:
                print(path, usb_info(path)[1:])
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
    elif sys.platform.startswith("linux"):
        for row in linux_devices():
            if linux_usb(row):
                print(row["path"], row.get("model"), row.get("serial"), row["size"])
    else:
        raise ValueError("unsupported host")
    return input("Whole USB disk device (empty cancels): ").strip()


def checked_header(data, lba, alternate, entries_lba):
    h = data[lba * SECTOR:(lba + 1) * SECTOR]
    require(len(h) == SECTOR and h[:8] == b"EFI PART", "missing GPT header")
    revision, size, crc, reserved = struct.unpack_from("<IIII", h, 8)
    require((revision, size, reserved) == (0x10000, 92, 0), "unexpected GPT format")
    require(zlib.crc32(h[:16] + bytes(4) + h[20:92]) == crc, "invalid GPT header CRC")
    require(struct.unpack_from("<QQ", h, 24) == (lba, alternate), "invalid GPT locations")
    require(struct.unpack_from("<QII", h, 72) == (entries_lba, 128, 128),
            "unexpected GPT entry layout")
    table = data[entries_lba * SECTOR:entries_lba * SECTOR + TABLE_SIZE]
    require(len(table) == TABLE_SIZE and zlib.crc32(table) == struct.unpack_from("<I", h, 88)[0],
            "invalid GPT table CRC")
    return h, table


def usb_write_plan(data, capacity):
    """Return bounded writes; never write the whole capacity or leave GPT at the old end."""
    require(len(data) % SECTOR == 0 and len(data) >= 66 * 1024 * 1024,
            "not a generated USB image")
    old_blocks = len(data) // SECTOR
    require(capacity % SECTOR == 0 and capacity >= len(data), "USB disk is too small")
    blocks = capacity // SECTOR
    require(data[510:512] == b"\x55\xaa" and data[450] == 0xee
            and struct.unpack_from("<II", data, 454) == (1, old_blocks - 1),
            "invalid protective MBR")
    primary, table = checked_header(data, 1, old_blocks - 1, 2)
    backup, back_table = checked_header(data, old_blocks - 1, 1, old_blocks - 33)
    require(table == back_table and primary[56:72] == backup[56:72],
            "GPT copies disagree")
    require(table[:16] == EFI_TYPE and not any(table[128:]), "expected one EFI partition")
    first, last = struct.unpack_from("<QQ", table, 32)
    require(first == 2048 and first <= last < old_blocks - 33,
            "invalid EFI partition bounds")
    boot = data[first * SECTOR:(first + 1) * SECTOR]
    require(boot[510:] == b"\x55\xaa" and struct.unpack_from("<H", boot, 11)[0] == SECTOR
            and struct.unpack_from("<II", boot, 28) == (first, last - first + 1),
            "invalid FAT32 partition geometry")

    def header(template, current, alternate, entries):
        h = bytearray(template)
        struct.pack_into("<QQQQ", h, 24, current, alternate, 34, blocks - 34)
        struct.pack_into("<Q", h, 72, entries)
        struct.pack_into("<I", h, 16, 0)
        struct.pack_into("<I", h, 16, zlib.crc32(h[:92]))
        return bytes(h)

    # Copy the image, except its old backup GPT when the target is larger.
    # The new backup table/header go at the actual end of the physical disk.
    front = bytearray(data)
    struct.pack_into("<I", front, 458, min(blocks - 1, 0xffffffff))
    front[SECTOR:2 * SECTOR] = header(primary, 1, blocks - 1, 2)
    front[-33 * SECTOR:] = bytes(33 * SECTOR)
    new_backup = table + header(backup, blocks - 1, 1, blocks - 33)
    if blocks == old_blocks:
        front[-33 * SECTOR:] = new_backup
        return [(0, bytes(front))]
    return [(0, bytes(front)), ((blocks - 33) * SECTOR, new_backup)]


def apply_plan(disk, plan):
    for offset, payload in plan:
        disk.seek(offset)
        for start in range(0, len(payload), 1024 * 1024):
            chunk = payload[start:start + 1024 * 1024]
            require(disk.write(chunk) == len(chunk), "short USB write")
    disk.flush()


def verify_plan(disk, plan):
    for offset, payload in plan:
        disk.seek(offset)
        for start in range(0, len(payload), 1024 * 1024):
            chunk = payload[start:start + 1024 * 1024]
            require(disk.read(len(chunk)) == chunk, "USB readback differs from image")


def confirm(prompt):
    require(input(f"Type {prompt} to continue: ").strip() == prompt, "cancelled; no write")


def write_usb(image, device):
    with image.open("rb") as source:
        require(stat.S_ISREG(os.fstat(source.fileno()).st_mode)
                and os.fstat(source.fileno()).st_size <= 128 * 1024 * 1024,
                "expected a generated USB image no larger than 128 MiB")
        data = source.read()
        device = device or choose_usb()
        require(bool(device), "cancelled; no write")
        info = usb_info(device)
        plan = usb_write_plan(data, info[1])
        print(f"USB target: {device}; {info[1]} bytes; {info[2:]}")
        print("WARNING: the target's existing partition map and files will be destroyed.")
        confirm("ERASE " + device)
        require(usb_info(device) == info, "USB target changed; no write")
        if sys.platform == "darwin":
            # Never force unmount. Keeping the input open prevents unmounting
            # a disk that contains the image itself.
            run("/usr/sbin/diskutil", "unmountDisk", device)
            require(usb_info(device) == info, "USB target changed after unmount")
        fd = os.open(device, os.O_RDWR | os.O_EXCL | os.O_NOFOLLOW)
        with os.fdopen(fd, "r+b", buffering=0) as disk:
            st = os.fstat(disk.fileno())
            require(stat.S_ISBLK(st.st_mode) and st.st_rdev == info[0],
                    "opened device differs from selected disk")
            # Recheck the identity and capacity after opening, before any write.
            require(usb_info(device) == info, "USB target changed before write")
            apply_plan(disk, plan)
            os.fsync(disk.fileno())
            verify_plan(disk, plan)
    print("USB image written and verified; safely eject the disk before removal.")


def verify_iso(image):
    require(image.stat().st_size % 2048 == 0, "not an ISO sector image")
    with image.open("rb") as f:
        f.seek(16 * 2048)
        primary = boot = False
        for _ in range(128):
            d = f.read(2048)
            require(len(d) == 2048 and d[1:6] == b"CD001", "invalid ISO descriptors")
            primary |= d[0] == 1
            boot |= d[0] == 0 and d[7:39].rstrip(b" \0") == b"EL TORITO SPECIFICATION"
            if d[0] == 255:
                require(primary and boot, "not an El Torito ISO")
                return
    raise ValueError("missing ISO terminator")


def linux_optical(device):
    require(re.fullmatch(r"/dev/sr[0-9]+", device), "select a whole optical drive")
    row = next((r for r in linux_devices() if r.get("path") == device), None)
    require(row is not None and row.get("type") == "rom" and inactive(row),
            "target is not an unmounted optical drive")
    return (device_stat(device), row.get("model"), row.get("serial"))


def optical_blank(device):
    toc = capture("xorriso", "-outdev", device, "-toc").decode(errors="replace")
    require(re.search(r"(?m)^\s*Media status\s*:\s*is blank\s*$", toc),
            "insert blank CD/DVD/BD media; existing discs are not erased")


def burn_iso(image, device):
    verify_iso(image)
    if sys.platform == "darwin":
        devices = capture("/usr/bin/hdiutil", "burn", "-list").decode(errors="replace")
        print(devices)
        device = device or input("Optical device path from list (empty cancels): ").strip()
        # hdiutil supplies the actual I/O registry path. Use exact displayed
        # fields; never let it silently choose an arbitrary default burner.
        fields = [field.strip() for line in devices.splitlines()
                  for field in line.split("\t")]
        require(device and not device.startswith("-") and "/" in device and device in fields,
                "select an exact optical device path shown by hdiutil")
        confirm("BURN " + device)
        require(capture("/usr/bin/hdiutil", "burn", "-list").decode(errors="replace") == devices,
                "optical drive list changed")
        run("/usr/bin/hdiutil", "burn", str(image), "-device", device,
            "-verifyburn", "-noaddpmap", "-noskipfinalfree", "-nooptimizeimage", "-nosynthesize")
    elif sys.platform.startswith("linux"):
        for row in linux_devices():
            if row.get("type") == "rom":
                print(row["path"], row.get("model"))
        device = device or input("Optical drive device (empty cancels): ").strip()
        info = linux_optical(device)
        optical_blank(device)
        print(f"Optical target: {device}; {info[1:]}")
        confirm("BURN " + device)
        require(linux_optical(device) == info, "optical drive changed")
        optical_blank(device)
        run("xorriso", "-as", "cdrecord", "-v", "dev=" + device, "-data", str(image))
        with image.open("rb") as source, open(device, "rb") as disc:
            while True:
                expected = source.read(1024 * 1024)
                if not expected:
                    break
                require(disc.read(len(expected)) == expected, "optical readback differs")
    else:
        raise ValueError("optical burning is supported on macOS and Linux")
    print("Optical image burned and verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("usb", "optical"))
    parser.add_argument("image", type=Path)
    parser.add_argument("device", nargs="?")
    args = parser.parse_args()
    try:
        require(sys.stdin.isatty() and sys.stdout.isatty(),
                "physical media writing requires an interactive terminal")
        require(args.image.is_file() and not args.image.is_symlink(), "image must be a regular file")
        (write_usb if args.kind == "usb" else burn_iso)(args.image.resolve(), args.device)
    except (ValueError, OSError, subprocess.SubprocessError, EOFError, KeyboardInterrupt) as exc:
        raise SystemExit(f"Media delivery stopped: {exc}")
