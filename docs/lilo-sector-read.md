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
