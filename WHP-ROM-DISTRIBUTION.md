# WHP firmware distribution

QEMU's WHP build may consume a precompiled firmware bundle built by the
QEMU repository's GitHub Actions workflow from its exact SeaBIOS gitlink.
The QEMU-side configurations and IDE option ROM are separate source inputs;
a firmware revision alone is not sufficient to identify the bundle.

The release must identify both source revisions, retain the license notices,
and make the corresponding source available alongside the binaries. A local
source build remains supported using this Makefile and the QEMU ROM build
rules. The CT1741 MCU firmware, if distributed, is a separate SDCC output;
it is not linked into the x86 BIOS. User-supplied controller ROM dumps are
never part of this distribution.

## Intel 8259A interrupt controller

The Intel 8259A is attested hardware, but not a downloadable firmware
target. Its priority resolver, interrupt request/service/mask registers
and cascade logic are silicon state machines. Intel documents programming
through initialization and operation command words, not a ROM image or
instruction upload interface. See the [Intel 8259A datasheet (231468-003),
pages 4 and 9–13](https://www.scs.stanford.edu/25sp-cs212/pintos/specs/8259A.pdf).

SeaBIOS owns the host-side initialization in `src/hw/pic.c`: ICW1=11h,
ICW2=08h/70h for real-mode BIOS vectors (or caller-provided bases),
ICW3=04h/02h for the IRQ2 cascade, ICW4=01h for 8086 mode, and final
masks FBh/FFh. The Intel PIIX3 implementation integrates the two controllers
and per-input ELCR registers; see the [Intel 82371FB/SB datasheet
(290550-001), section 2.5.3](https://bitsavers.trailing-edge.com/components/intel/pci/290550-001_82371FB_82371SB_PCI_ISA_IDE_Xcelerator_199605.pdf).
The QEMU queue, priority, edge and level behavior belongs in the device
model, not in a fabricated PIC ROM or in the CT1741 MCU firmware bundle.
