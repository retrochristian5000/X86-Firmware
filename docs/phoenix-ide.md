# Phoenix EDD IDE compatibility

Phoenix Enhanced Disk Drive Specification 1.1 (T10/95-153r0,
printed pp. 5-6) defines the 16-byte FDPT extension. Bit 4 of
options describes ATA LBA taskfile addressing, bit 6 identifies a
packet device and bit 8 indicates interrupt-driven packet readiness.
The legacy ATAPI path uses PACKET with the LBA taskfile bit clear.
Report that same head prefix, clear option bit 4 for packet devices,
and retain the existing ATA disk prefix and LBA option.

Historical ATAPI IDENTIFY PACKET DEVICE word 0 bits 6:5 encode
packet readiness (01b = interrupt DRQ). Retain that indication for
the EDD table only; do not change the existing polling protocol.
The EDD 3 device path distinguishes ATA from ATAPI. Report ATAPI
with device 0/1 and LUN 0 for the implemented single-LUN optical
drive, for both the 66-byte Phoenix and 74-byte T13 forms.
Preserve the existing returned base size and path lengths. The
boot probe uses temporary hard disks and an empty ATAPI CD drive.
No changes to ATA CHS command addressing, transfer mode negotiation
or removable-media command execution.

References:
- Phoenix EDD 1.1, sections 2.4.3 and 2.4.9:
  https://www.t10.org/ftp/t10/document.95/95-153r0.pdf
- RBIL EDD 3.0 parameter table:
  https://delorie.com/djgpp/doc/rbinter/it/73/2.html
- ATAPI CD-ROM Specification draft 1.2, IDENTIFY PACKET DEVICE:
  https://www.scribd.com/document/930457217/ATAPI-1-2
