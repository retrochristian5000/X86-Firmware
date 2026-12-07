# AMI-era ISA audio resource reporting

1998/1999 AMIBIOS setup manuals expose IRQ and DMA reservations for
legacy ISA devices. This is resource management, not a proprietary
PCM playback interrupt. The optional PnP BIOS runtime can now report
one fixed Sound Blaster 16 compatible DSP/mixer node (PNPB003).
The record is etc/isa-sb16-fixed-v1: little-endian 16-bit DSP base,
IRQ, 8-bit DMA, 16-bit DMA and three reserved zero bytes. QEMU reports
only a realized unambiguous card with conventional resource settings.
CT2230 supports software IRQ/DMA changes, so is excluded from the
immutable node, as are multiple cards. ISA PnP CSNs remain zero.

The three I/O ranges describe implemented DSP/mixer decoding at
base+4 through +6, +10, and +12 through +15. Optional FM, MPU-401,
gameport, and CD interfaces are not claimed by this node. This is
not a complete card inventory or a guarantee of driver auto-binding;
legacy driver configuration still uses the DSP base itself.
PnP BIOS 00h/01h return this resource node only on supported PIIX
systems without ACPI, with PNPBIOS_RUNTIME and AMI_BIOS_EXTENSIONS.
02h still rejects configuration writes. The existing PCI IRQ mask
continues to reserve the configured SB16 IRQ, including CT2230's
boot-time IRQ. No changes to DMA ownership or audio signal processing.

References:
- AMI BIOS setup, PnP/PCI resource reservations:
  https://www.manualzz.com/doc/4215012/ami-bios-user%E2%80%99s-guide
- Microsoft Legacy Plug and Play Guidelines, PNPB003:
  https://github.com/kernkonzept/io/blob/master/io/doc/acpi-pnp-ids.txt
- PnP BIOS Specification 1.0A, runtime services:
  https://www.manualshelf.com/manual/intel/dp55sb/plug-and-play-bios-specification.html
- ACPI resource descriptor DMA transfer type:
  https://uefi.org/specs/ACPI/6.5/06_Device_Configuration.html
