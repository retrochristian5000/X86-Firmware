# Intel IDE geometry and LILO's LI stop

Intel's Pentium II Processor Low-Power Module Development Kit Manual,
section 5.3.3 (printed page 5-5), documents the General Software
Embedded BIOS choices User, Physical, LBA and Phoenix CHS translation.
It warns that switching an already formatted drive to a different
translation may make its data appear missing or corrupt. These are
setup policies, not a new Intel-exclusive BIOS interrupt.

LILO's manual and 21.4.4 documentation explain that LI means the
first stage reached its attempted second-stage handoff, without the
second-stage loader printing its initial L. Geometry mismatch or
a moved boot.b without reinstalling LILO are documented causes.
This symptom alone does not establish an ATA controller fault.

QEMU already supports per-drive logical geometry overrides via
ide-hd lcyls/lheads/lsecs, conveyed to SeaBIOS in bios-geometry.
The host parser previously accepted arbitrary separators, overflowed
decimal values and narrowed 32-bit fields before validating their
ranges. Reject incomplete, overflowing, malformed, zero or
unrepresentable head/sector counts before narrowing; apply the
existing 1024-cylinder cap before narrowing. Invalid records are
logged and ignored, including when an invalid duplicate precedes a
valid record. Automatic translation remains unchanged.

For an existing image, obtain the geometry used when LILO was
installed (e.g. saved lilo -v3 output or the old BIOS geometry).
Use a copy or temporary snapshot for tests. Explicitly select
the original logical cylinder/head/sector counts only when known.
Do not guess a new mapping, repartition or reinstall the loader on
the original image merely because LI appeared. Compare BIOS AH=08h
geometry with LILO's expectations, and compare CHS and EDD reads
of the mapped second-stage sectors. The new native regression
tests the actual geometry parser and lookup, not a real LILO boot.

References:
- Intel Pentium II Processor Low-Power Module Development Kit Manual,
  section 5.3.3, printed page 5-5:
  https://datasheets.chipdb.org/Intel/x86/Pentium%20II/27325101.pdf#page=45
- LILO manual, boot error codes:
  https://manpages.debian.org/wheezy/lilo/lilo.8.en.html
- LILO 21.4.4 README:
  https://github.com/iamroot-x86-10/lilo-21.4.4
