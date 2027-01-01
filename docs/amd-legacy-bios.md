# AMD legacy BIOS compatibility

AMD's K86 Family BIOS and Software Tools Developers Guide (June 1997)
and Embedded AMD-K6 Processors BIOS Design Guide (23913A, November 2000,
printed pp. 11-12) recommend checking CPUID availability and the
advertised maximum standard and extended functions before using CPU
signature, feature, cache or brand data.

SeaBIOS now bounds ordinary leaves 1..FFh and 80000001h..800000FFh
against their corresponding maximum before executing them; absent
leaves return zeroes. The existing EFLAGS.ID check remains. Root
queries and other vendor/hypervisor namespaces retain their previous
behavior. The low-level wrapper explicitly selects subleaf zero
because its public interface does not accept a subleaf argument.

The build now accepts BIOS_CPU=k6, k6-2, k6-3 and athlon.
Compiler architecture names are not QEMU CPU model names:
k6-3 is the compiler spelling; k6-iii is the QEMU profile.
The default is still i386. Existing compiler object probes and
incremental build stamps apply. Disable compiler-generated MMX,
SSE, SSE2, 3DNow! and enhanced 3DNow! in these profiles to avoid
changing guest SIMD state in BIOS interrupt services.

No AMD-specific MSR is written by this change. WHCR write allocation
differs by K6 model and stepping and may depend on motherboard memory
decoding; do not assume Intel MTRRs or blindly write C0000082h.
AMD K6 SMM state-save layout and AMD chipset initialization require
separate CPU/platform work. These build profiles do not turn an
Intel i440FX machine into a Super Socket 7 motherboard.

Tests exercise compiler profile invalidation and mocked CPUID
ranges. No performance or Windows 98 compatibility claim is made.

References:
- AMD K86 Family BIOS and Software Tools Developers Guide, June 1997:
  https://manualzz.com/doc/48743978/amd-k86-family-bios-and-software-tools-developers-guide
- AMD 23913A, pp. 11-12:
  https://www.amd.com/content/dam/amd/en/documents/archived-tech-docs/application-notes/23913a.pdf#page=23

## AMD APU and Fusion Controller Hub storage

On an APU mainboard, SeaBIOS needs to work with the separate Fusion Controller
Hub (FCH). AMD document 48671 identifies A55 as Hudson-D2. Its SATA controller
can be configured in IDE, AHCI or RAID mode; the BIOS must not infer that
an AMD vendor ID alone is authorization to change the mode or expose RAID
members as independent disks.

The standard AHCI path now:

- checks and enables GHC.AE before asserting GHC.HR, including controllers
  that need more than one enable write; waits up to the specified one second
  for host reset and verifies AE again after reset;
- clears inherited global interrupt enable because the BIOS driver polls;
  does not enable PCI bus mastering or allocate port devices until the HBA
  has responded to initialization;
- waits for slot-zero retirement in PxCI and the final hardware task-file
  status, not a possibly early PIO Setup FIS or a descriptor interrupt.
  This also avoids dependence on PxIS.DPS, which may be absent on Hudson
  FCH even after a successful transfer (AMD erratum 41).
- rejects an all-ones register window or a slot already active before
  issuing a command.

AMD erratum 43 also describes a spurious interrupt-vector 7Fh during A20M
port accesses. The existing IVT initialization already gives 7Fh a valid
default IRET handler; no extra chipset-specific vector rewrite is needed.
Erratum 39, concerning PM timer reads during concurrent DMA, still needs
separate platform/processor-revision work; this patch does not write
AMD-specific MSRs, change the SATA class, or implement a chipset cold POST.

The host-register fixture models a dual-mode FCH with delayed AE acceptance,
a reset that clears AE, an 800ms reset, sparse ports, and a dead controller.
The command fixture also covers missing interrupt status, early PIO Setup,
error and timeout cases. Physical A55/Hudson hardware and a complete
EFI-to-SeaBIOS boot have not been verified.

References:
- AMD 48671 Rev. 3.00, errata 39, 41, 43:
  https://www.amd.com/content/dam/amd/en/documents/archived-tech-docs/errata/48671.pdf
- AHCI 1.3.1, sections 10.1.2 and 10.4.3:
  https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/serial-ata-ahci-spec-rev1-3-1.pdf
- Linux libahci enable-bit retry control:
  https://github.com/torvalds/linux/blob/master/drivers/ata/libahci.c

### Storage ownership after GRUB/UEFI

AHCI 1.2 and later may advertise CAP2.BOH. The SeaBIOS payload requests
BOHC.OOS before resetting the HBA, preserves the previous firmware's SMI
enable during the request, and allows up to 25 ms for normal release or
two seconds once BIOS busy is observed. If ownership remains asserted,
the controller is skipped instead of forcibly resetting firmware-owned
I/O. Older controllers and controllers without BOH retain the original
reset path. The command engine is stopped and acknowledged before the
FIS receive engine is stopped; DMA addresses are only installed after
both acknowledge. Probe and registered drive share the same reserved
buffers. On a failed stop their allocations are retained. Physical
link negotiation has a bounded one-second window and uses the full DET
field. See AHCI 1.3.1 sections 3.1.10, 3.1.11, 10.1.2 and 10.6.

The simulated ownership and engine tests are not proof that any specific
HP board advertises BOH, or that EFI has relinquished all other devices.

### RAID mode and shared PCI expansion ROMs

A device classified as PCI mass storage RAID (0104h) is not treated as
generic AHCI (0106h). The AMD 1002:4391 compatibility match is limited
to SATA class, so it cannot claim a RAID-class device solely by ID.
An actual RAID volume requires the controller's compatible legacy
option ROM or another driver that exposes logical volumes. SeaBIOS
does not switch SATA modes, assemble an array or expose its physical
members in place of the logical volume.

The PCI Firmware 3.0 device-ID list (PCIR revision 3 or greater) permits
a single legacy ROM image to support multiple controller IDs from the
same vendor. ROM discovery validates that list within the selected
image, does not interpret legacy VPD fields as lists, and skips EFI
images. An explicitly supplied RAID ROM must match the vendor and
device (directly or through the list); a mismatched override is not
executed. When necessary, the PCI ROM read temporarily enables memory
decoding and restores both the expansion ROM BAR and command register
without enabling bus mastering. See PCI Firmware Specification 3.0
sections 5.1.2, 5.1.3 and 5.2; the published EDK II PCI 3.0 structure:
https://github.com/tianocore/edk2/blob/master/MdePkg/Include/IndustryStandard/Pci30.h

The host regression tests use synthetic controller IDs and register
responses. They are not evidence that the HP's physical RAID ROM is
present or that a proprietary array format is supported.
