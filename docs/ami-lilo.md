# AMI-era LILO compatibility

LILO 21.4.4 documents an unresolved boot failure on some AMI systems
when the Hard Disk Type 47 RAM area was set to 0:300 instead of DOS 1K.
SeaBIOS already places fixed disk parameter tables in the reserved EBDA
and exposes them via INT 41h/46h. Keep this layout; do not recreate the
old IVT-area placement or claim to reproduce the historical fault.

LILO geometric addressing uses BIOS CHS reads. Linear addressing
converts linear sectors using BIOS geometry, and lba32 uses EDD packet
reads when available. CHS requests now validate representable geometry
and the complete request against the smaller of geometry and known
media capacity. Unknown capacity (all ones) retains the geometry bound.
This prevents a rounded or inconsistent host geometry from forwarding
a read past the real disk. Preserve existing cylinder reservation,
drive numbering, EDD packet semantics and boot signature checks.

The new native regression executes the actual basic_access function
with mocked disk I/O. It tests compact reads across a track and cylinder,
the 1024-cylinder boundary, rounded media capacity, invalid geometry and
tiny disks. This is not a boot of LILO itself.

References:
- LILO 21.4.4 README, Other problems and Disk geometry:
  https://github.com/iamroot-x86-10/lilo-21.4.4
- lilo.conf(5), geometric, linear and lba32:
  https://manpages.debian.org/jessie/lilo/lilo.conf.5.en.html
- Linux Large Disk HOWTO, section 5:
  https://linux.die.net/HOWTO/Large-Disk-HOWTO-5.html
- RBIL INT 13h AH=02h and AH=08h:
  https://fd.lod.bz/rbil/interrup/bios/1302.html
  https://fd.lod.bz/rbil/interrup/bios/1308.html
