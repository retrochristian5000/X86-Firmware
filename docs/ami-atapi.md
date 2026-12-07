# AMI-era ATAPI compatibility

AMIBIOS 98 Technical Reference (May 1999), printed pages 132-135,
documents INT 13h functions 4Ah-4Eh for CD-ROM boot/emulation and
disk hardware configuration. These overlap standardized El Torito
and EDD services; the AMI documentation is not a license to invent
vendor-specific commands. The specification packet distinguishes
an ATAPI driver in the boot image from an ATA/ATAPI device itself.

ATA/ATAPI IDENTIFY PACKET DEVICE word 0 bits 1:0 determine the
command packet length (00b = 12 bytes, 01b = 16 bytes).
Previously the legacy ATA driver always transmitted six words.
Now the per-drive packet length is saved at discovery and passed
to scsi_fill_cmd, and PACKET sends exactly six or eight words.
Reserved encodings are rejected at discovery; the transmit path
also rejects invalid saved lengths before hardware I/O.
READ(16) remains unavailable on a 12-byte device. The existing
PIO data-phase bounds, El Torito emulation and AHCI paths are unchanged.
The new regression tests the actual PACKET sender with mocked I/O
and all IDENTIFY word encodings. It is not a real optical boot test.

References:
- AMIBIOS 98 Technical Reference, chapter 9, printed pp. 132-135:
  https://ptacts.uspto.gov/ptacts/public-informations/petitions/1459466/download-documents?artifactId=bG5WN2gV_MI3x8JC7S2kwt39OvQ9Txv96MZuJH5XOdXezD2wo3GMuYE#page=139
- ATAPI CD-ROM Specification, working draft revision 1.2, section 4.4:
  https://cygnus.speccy.cz/download/datasheety/atapi.pdf
- ATA IDENTIFY packet size field, smartmontools source:
  https://sources.debian.org/src/smartmontools/7.2-1/ataidentify.cpp
