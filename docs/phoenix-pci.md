# Phoenix BIOS32 and PCI interrupt routing compatibility

PhoenixBIOS 4.0 Revision 6, Technical Reference pp. 68-70,
documents the INT 1Ah PCI services. The PCI BIOS Specification 2.1
(26 August 1994), section 3.3, cites the Phoenix BIOS32 directory
proposal of 24 May 1993. Section 3.3.2 defines BL=0 as the service
lookup function and AL=81h for an unsupported function, distinct
from AL=80h for an unavailable service. SeaBIOS previously did
not check BL before looking up $PCI. It now returns the appropriate
error without changing the successful lookup ABI.

Section 4.2.2 defines the IRQ routing buffer negotiation and
16-byte entries. Retain the exact validated $PIR copy size at POST;
B10Eh and B10Fh reject an inconsistent runtime signature, revision
or size before reading/copying entries. This also prevents a
header-size subtraction from wrapping. For a valid empty table,
B10Eh returns zero bytes without accessing the destination pointer.
The existing 16:16 and 16:32 calling conventions, size negotiation,
exclusive IRQ bitmap and chipset routing policy are unchanged.

Native tests cover all 16-bit table size values, exact-copy
extent matching and assembly of the extended boot probe. The guest
probe distinguishes unsupported BIOS32 selectors and absent
services before requesting $PCI and comparing routing buffers.
It requires a guest run with the fork's PCI configuration.
This is not a new PCI special-cycle or downstream routing implementation.

References:
- PhoenixBIOS 4.0 Revision 6 User's Manual, technical reference:
  https://www.manualzz.com/doc/7051836/phoenix-technologies-4.0-revision-6-bios-user-s-manual
- PCI BIOS Specification 2.1, sections 3.3.2 and 4.2.2:
  https://www-online.kek.jp/~yasu/Parallel-CAMAC/bios21spec.pdf
