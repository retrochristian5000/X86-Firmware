# AMI-compatible PATA discovery

AMIBIOS 98 Technical Reference, chapter 4 (BIOS data) and chapter 9
(INT 13h functions 08h and 48h), describes fixed and extended drive
parameter tables. Source:
https://ptacts.uspto.gov/ptacts/public-informations/petitions/1459466/download-documents?artifactId=bG5WN2gV_MI3x8JC7S2kwt39OvQ9Txv96MZuJH5XOdXezD2wo3GMuYE#page=37

With CONFIG_AMI_BIOS_EXTENSIONS, AH=08h returns ES:DI from the actual
fixed-disk vector for the first two mapped PATA disks (INT 41h/46h).
Later PATA disks return a null pointer; geometry remains available.
CD emulation does not manufacture a fixed-disk table.

AH=48h retains the existing standard EDD 1.1 DPTE layout, but gives
each mapped ATA and ATAPI drive a distinct low-memory table. A later
query for a different drive cannot overwrite an earlier drive's table.
The two layouts are not identical: AMIBIOS 98 documents revision 10h;
SeaBIOS continues to advertise its standard DPTE revision 11h.
See https://fd.lod.bz/rbil/interrup/io_disk/1348.html for EDD details.

The firmware reports actual controller port addresses, device selection
and IRQs; it does not enable DMA or change disk geometry or contents.
EDD output buffers are checked for 16-bit segment wrap before writing,
and the EDD 3.x reserved byte is initialized before checksumming.

The regression probe boots disposable images with three PATA disks.
Windows 98 protected-mode IDE detection still requires working PCI and
ATA controller emulation; this change does not establish a Windows fix.
