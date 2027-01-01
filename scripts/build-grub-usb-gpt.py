#!/usr/bin/env python3
"""Wrap a populated FAT32 ESP in a 512-byte-sector GPT disk image."""
import hashlib
import pathlib
import shutil
import struct
import sys
import uuid
import zlib

SECTOR = 512
FIRST = 2048
COUNT = 128
ENTRY = 128
TABLE_SECTORS = COUNT * ENTRY // SECTOR
EFI_TYPE = uuid.UUID("c12a7328-f81f-11d2-ba4b-00a0c93ec93b").bytes_le


def make_disk(esp, output):
    size = esp.stat().st_size
    if size % SECTOR or size < 64 * 1024 * 1024:
        raise ValueError("invalid FAT32 ESP size")
    sectors = size // SECTOR
    with esp.open("rb") as source:
        boot = source.read(SECTOR)
    bps, = struct.unpack_from("<H", boot, 11)
    hidden, total, fat_size = struct.unpack_from("<III", boot, 28)
    if (boot[510:] != b"\x55\xaa" or bps != SECTOR or hidden != FIRST
            or total != sectors or not fat_size
            or struct.unpack_from("<H", boot, 17)[0]
            or struct.unpack_from("<H", boot, 22)[0]):
        raise ValueError("invalid FAT32 ESP boot sector or partition offset")

    # A MiB-aligned ESP, with a separate backup GPT at the end.
    last = FIRST + sectors - 1
    blocks = FIRST + sectors + FIRST
    backup = blocks - 1
    last_usable = backup - TABLE_SECTORS - 1
    if blocks > 0xffffffff or last > last_usable:
        raise ValueError("USB image exceeds supported GPT geometry")
    with esp.open("rb") as source:
        digest = hashlib.sha256()
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    identity = digest.hexdigest()
    disk_guid = uuid.uuid5(uuid.NAMESPACE_URL, "whp-seabios/disk/" + identity).bytes_le
    part_guid = uuid.uuid5(uuid.NAMESPACE_URL, "whp-seabios/esp/" + identity).bytes_le
    table = bytearray(COUNT * ENTRY)
    struct.pack_into("<16s16sQQQ", table, 0, EFI_TYPE, part_guid, FIRST, last, 0)
    name = "WHP SeaBIOS EFI".encode("utf-16le")
    table[56:56 + len(name)] = name
    table_crc = zlib.crc32(table)

    def header(current, alternate, table_lba):
        h = bytearray(SECTOR)
        struct.pack_into("<8sIIIIQQQQ16sQIII", h, 0, b"EFI PART",
                         0x10000, 92, 0, 0, current, alternate,
                         2 + TABLE_SECTORS, last_usable, disk_guid,
                         table_lba, COUNT, ENTRY, table_crc)
        struct.pack_into("<I", h, 16, zlib.crc32(h[:92]))
        return h

    mbr = bytearray(SECTOR)
    struct.pack_into("<B3sB3sII", mbr, 446, 0, b"\0\x02\0", 0xee,
                     b"\xff\xff\xff", 1, blocks - 1)
    mbr[510:] = b"\x55\xaa"
    with output.open("xb") as disk, esp.open("rb") as source:
        disk.truncate(blocks * SECTOR)
        disk.write(mbr)
        disk.write(header(1, backup, 2))
        disk.write(table)
        disk.seek(FIRST * SECTOR)
        shutil.copyfileobj(source, disk)
        disk.seek((backup - TABLE_SECTORS) * SECTOR)
        disk.write(table)
        disk.write(header(backup, 1, backup - TABLE_SECTORS))

    # Verify the on-disk payload and both independently checksummed GPTs.
    with output.open("rb") as disk, esp.open("rb") as source:
        if disk.read(SECTOR) != mbr:
            raise ValueError("protective MBR readback failed")
        for current, alternate, table_lba in (
                (1, backup, 2), (backup, 1, backup - TABLE_SECTORS)):
            disk.seek(current * SECTOR)
            actual = bytearray(disk.read(SECTOR))
            crc, = struct.unpack_from("<I", actual, 16)
            actual[16:20] = b"\0" * 4
            if zlib.crc32(actual[:92]) != crc:
                raise ValueError("GPT header CRC readback failed")
            if struct.unpack_from("<QQ", actual, 24) != (current, alternate):
                raise ValueError("GPT header location readback failed")
            disk.seek(table_lba * SECTOR)
            read_table = disk.read(COUNT * ENTRY)
            if read_table != table or zlib.crc32(read_table) != table_crc:
                raise ValueError("GPT entry array readback failed")
        disk.seek(FIRST * SECTOR)
        while expected := source.read(1024 * 1024):
            if disk.read(len(expected)) != expected:
                raise ValueError("ESP readback failed")
    print("Verified protective MBR, primary/backup GPT and complete FAT32 ESP")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: build-grub-usb-gpt.py ESP OUTPUT_IMG")
    try:
        make_disk(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"USB GPT: {exc}")
