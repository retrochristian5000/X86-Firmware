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
