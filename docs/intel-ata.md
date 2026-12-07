# Intel ATA controller initialization

Intel 82371AB PIIX4 (April 1997), section 5.1.10, specifies
IDETIM bit 15 for each channel; PCICMD I/O enable also gates
legacy ATA ports. Sections 5.1.12 and 5.1.13 specify zero
UDMACTL and UDMATIM for operation without Ultra DMA/33.
SeaBIOS already initializes the two IDETIM words to 8000h.
Explicitly clear the PIIX4-only UDMA registers before that
sequence, without touching the PIIX3 reserved offsets.
This preserves the current compatible timing policy and
does not negotiate device-side transfer modes or change ATA DMA.

QEMU's opt-in PIIX4 strict-decode property applies its existing
PIIX3 decode logic to PIIX4, including configuration writes,
reset and migration. The default remains unchanged. The
native regression checks the firmware POST write sequence;
QEMU's IDE qtest checks both primary and secondary port decode.

Reference: Intel 82371AB PIIX4 datasheet, April 1997,
sections 5.1.10 and 5.1.12–13:
https://0x04.net/~mwk/doc/intel/82371ab.pdf

## ATA/ATAPI-7 boot-sector write completion

T13/1532D Volume 1 Revision 4b (April 21, 2004), sections
6.14, 6.15 and 6.17, defines FLUSH CACHE (E7h), FLUSH CACHE
EXT (EAh) and IDENTIFY DEVICE word 83. A BIOS ATA write
starting at LBA zero now requests a flush after successful
PIO or DMA completion. Select EXT only with valid word 83
and both extended-flush and 48-bit support; otherwise use
the ordinary command if advertised. Older devices with
no advertised flush retain their existing behavior.
The non-data command has a separate 60-second firmware
timeout because cache flushing can take over 30 seconds.
A failed flush reports an INT 13h error; the sector may
already have been transferred and its persistence is uncertain.
Other BIOS writes, reads, and ATAPI devices are unchanged.
This is a firmware policy for MBR writes, not an ATA-7
requirement to flush after every write. Backend durability
still depends on QEMU's storage/cache configuration.

Reference: T13/1532D Volume 1 Revision 4b, April 21, 2004,
sections 6.14–6.15 and IDENTIFY DEVICE word 83:
https://www.t13.org/standards-expired
https://www.scribd.com/document/756504845/AT-Attachment-with-Packet-Interface-7-Volume-1
