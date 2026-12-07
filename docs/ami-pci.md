# AMI-era PCI BIOS compatibility

PCI BIOS 2.1 services (INT 1Ah/B1xx) are standard interfaces used by
period AMIBIOS systems. Windows 98 supports both real-mode and
protected-mode PCI BIOS IRQ routing queries (Microsoft KB 182604 and
182628). These corrections apply to the standard PCI BIOS, not to an
undocumented AMI vendor interrupt.

PCI discovery functions B102h and B103h depend on the PCI iterator.
Both CAM and generic configuration iterators must stop at the full
integer end of their bus, including bus FFh; truncating a candidate
BDF to 16 bits before checking the boundary can wrap into bus zero.

B10Fh uses the PIRQ router address recorded in the generated PIR
table. The conventional PIIX3/4 router at 00:01.0 and VS440FX PIIX3
at 00:07.0 are supported only after matching the live vendor/device ID.
The IRQ bitmap, allowed PIRQ registers and ELCR readback checks remain
in force. Other routers and subordinate-bus steering remain unsupported.

References:
- PCI BIOS Specification 2.1, sections 4.1.2, 4.1.3, 4.2.3:
  https://www-online.kek.jp/~yasu/Parallel-CAMAC/bios21spec.pdf
- Microsoft KB 182604: https://helparchive.huntertur.net/document/105286
- Microsoft KB 182628: https://helparchive.huntertur.net/document/105879
- Ralf Brown's Interrupt List, B10Ah:
  https://fd.lod.bz/rbil/interrup/bios_expansion/1ab10a.html
