# Device-native video firmware

This directory is reserved for programs executed by a display device's
own non-x86 processor, not by the guest CPU. No native video image or
processor implementation is supplied yet.

Keep the x86 INT 10h/VBE interface and display register programming in
`vgasrc/`. The existing VGA option ROMs remain x86 binaries, including
the Cirrus, ATI, Bochs and Geode variants. PCI option ROMs for Open
Firmware or EFI are also separate guest firmware interfaces, not
device-native programs.

Before adding a native image, document the actual processor and ISA,
reset and memory layout, device interface, toolchain, license and image
provenance. Give each chip its own build and tests; keep the output
separate from `vgabios.bin`. The default SeaBIOS build must not require
a device-specific compiler. QEMU must explicitly select and load the
image into the modeled device, never into the x86 option-ROM loader.

The existing `../ct1741/` build is an example of separate device-native
firmware, not a video processor implementation.

References:
- SeaVGABIOS: https://github.com/coreboot/seabios/blob/master/docs/SeaVGABIOS.md
- UEFI 2.10 PCI expansion ROM code types:
  https://uefi.org/specs/UEFI/2.10/14_Protocols_PCI_Bus_Support.html
