# LILO sector transfer consistency

LILO 21's README, quoted in a Debian boot mailing-list message
(2003-07-05), describes LI as a loaded but non-executing second stage.
Disk geometry mismatches and moved boot.b are documented causes.
Do not infer a particular cause from LI alone.

Both CHS and EDD requests reach the common disk dispatcher.
A successful short READ or WRITE was previously returned as success
even when the backend changed the sector count. Now a short
successful transfer returns controller error 20h, with the backend's
reported partial count retained. An impossible count greater than
requested returns controller error and zero count. Existing error
handling, transfer-size limits, CHS mapping, verify/seek behavior
and non-data command semantics remain unchanged. Do not retry or
replay writes automatically.

The native test compiles the actual dispatcher with deterministic
backend replies in both 16- and 32-bit paths. The synthetic BIOS
boot probe constructs a temporary IDE disk, fixes the geometry
at 64/16/63, and compares CHS and EDD reads to known sector contents
across track and cylinder boundaries. No actual LILO binary or
existing guest disk is modified or used. The guest probe is not
proof of an actual LI repair.

References:
- LILO 21 README excerpt, Debian boot mailing list:
  https://lists.debian.org/debian-boot/2003/07/msg00083.html
- BIOS INT 13h disk access and partial reads:
  https://wiki.osdev.org/Disk_access_using_the_BIOS_%28INT_13h%29

## LILO release coverage

LILO 21.3/21.4 introduced and refined EDD lba32 addressing;
version 22 made it the default. Version 22.5 introduced runtime
BIOS disk identification using 32-bit MBR volume IDs, and 22.5.7
revised first-stage I/O and geometry diagnostics. LILO 24.2 retains
the legacy addressing choices. These are loader changes, not new
ATA opcodes.

The synthetic sector probe now uses two IDE disks with distinct
disk IDs at offset 1B8h and distinct capacities. It boots each
physical disk in turn via bootindex, checks DL=80h and the
AH=08h drive count, and compares sector-zero IDs from CHS and
EDD reads on BIOS drives 80h and 81h. AH=48h must report the
matching capacity and 512-byte sector size. The original track
and cylinder boundary checks remain. This models the disk
identity dependency of LILO 22.5; it does not execute LILO itself.
All images are disposable.

References:
- LILO 21.3 release announcement:
  https://groups.google.com/g/comp.os.linux.hardware/c/Hl1cfWvIo9g
- LILO configuration manual:
  https://manpages.debian.org/unstable/lilo/lilo.conf.5.en.html
- LILO historical changelog, 22.5 and 22.5.7:
  https://github.com/deepin-community/lilo/blob/master/CHANGELOG_old

## Dual-boot chainloading

LILO 20 supported explicit map-drive remapping; LILO 22.5 added
dynamic boot-as and master-boot options. LILO, not SeaBIOS, owns
the mapping and partition handoff. A new synthetic regression
relocates an MBR, optionally installs a minimal read-only INT 13h
drive swap hook, reads the selected partition boot sector via EDD,
and transfers control with DL=80h and a partition entry pointer.
The second stage tests CHS and EDD reads of unique disk markers.
It covers same-disk and second-disk chainloading with disposable
images. This is a model of the BIOS interface, not actual LILO,
DOS or Windows boot testing. No production mapping is changed.

References:
- LILO 20 CHANGES:
  https://sources.debian.org/src/lilo/20-0.1/CHANGES
- lilo.conf(5), other, table, map-drive, boot-as and master-boot:
  https://linux.die.net/man/5/lilo.conf
