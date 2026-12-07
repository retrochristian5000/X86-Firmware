# AMI-era ISA resource discovery

The optional PnP BIOS runtime interface can now expose a fixed NE2000
compatible ISA device (PNP80D6) when AMI_BIOS_EXTENSIONS is enabled and
QEMU publishes exactly one realized NE2000 adapter resource record.
The standard PnP BIOS functions 00h/01h return the count and device node;
02h rejects configuration changes to this fixed device.

QEMU publishes etc/isa-ne2000-fixed-v1 as four bytes: little-endian
16-bit I/O base, IRQ byte, zero reserved byte. The firmware validates
the record before constructing the 32-port I/O range and IRQ descriptor.
Missing, invalid or ambiguous records do not produce a node.

This is a boot-time snapshot, not a live resource allocator. The card
is a jumper-configured legacy device, not an ISA Plug and Play serial
isolation participant; function 40h still reports zero assigned CSNs.
Do not infer an ISA PnP card count from the fixed-device node count.
The existing PIIX and no-ACPI restrictions and opt-in runtime default
remain in place. This is a standard AMI-era compatibility service, not
a newly reverse-engineered proprietary AMI interrupt.

References:
- Plug and Play BIOS Specification 1.0A, sections 4.5 and 4.7.3:
  https://www.manualshelf.com/manual/intel/dp55sb/plug-and-play-bios-specification.html
  https://techshelps.github.io/MSDN/SPECS/PLATFRM1/D3/S1CE6B.HTM
- Microsoft PC 98 Hardware Design Guide, ISA device requirements:
  https://techshelps.github.io/MSDN/PC98/HTML/xappd_98_5.htm
- Linux NE2000 compatible ID mapping:
  https://android.googlesource.com/kernel/msm/+/c1cb6b7fb5190ad55b31aa3289d48fedd288ddaa/drivers/net/ne.c
