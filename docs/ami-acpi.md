# AMI-era ACPI compatibility

Windows 98 requires ACPI 1.0 compliant firmware and hardware (Microsoft
KB 195218). QEMU's PIIX path already emits a revision-zero RSDP and an
ACPI 1.0 revision-one FADT and supports strict-acpi1-fadt. SeaBIOS now
interprets revision-one FADT fields according to that revision: later
extended DSDT/FACS pointers, RESET_REG and HW_REDUCED_ACPI are not
interpreted from a legacy FADT. A modern FADT's invalid extended DSDT
pointer can fall back to a separately validated legacy DSDT.

The FACS has no checksum. Its address must be 64-byte aligned, its
length at least 64 bytes, and the complete structure must fit within
the known ACPI table allocation (when available). A legacy wake vector
must be below 1 MiB because SeaBIOS uses a real-mode far call. No new
sleep states, vendor IDs or proprietary AMI BIOS calls are advertised.
These changes do not establish Windows 98 S3/S4 compatibility.

Modern FADTs can describe the PM1a control block and PM timer using
extended Generic Address Structures. Firmware prefers a complete,
usable System I/O descriptor over the legacy port. An absent extended
address retains the legacy path; an unsupported nonzero descriptor
is not converted into a port. Legacy byte-length checks and the
hardware-reduced ACPI exclusion remain in force. This does not add
MMIO fixed-register access or change the guest-visible tables.

ATX-style soft-off through APM uses the QEMU PC S5 contract
(SLP_TYP=0), not a universal physical-board sleep type. Preserve
unrelated PM1a control bits, reject missing or out-of-range ports
and all-ones control reads, and return APM error 60h when no supported
shutdown path is available. Xen and non-QEMU firmware must not assume
QEMU's sleep type. No standby, suspend, physical PSU or power-button
event implementation is added. The APM boot-sector regression covers
both pc and q35 with ACPI enabled and disabled.

References:
- ACPI 6.5, section 4 (PM1 control registers and sleep transitions):
  https://uefi.org/specs/ACPI/6.5/04_ACPI_Hardware_Specification.html
- ACPI 6.6, section 5.2.9 (FADT and extended register addresses):
  https://uefi.org/specs/ACPI/6.6/05_ACPI_Software_Programming_Model.html
- ACPI 1.0b, sections 5.2.5 and 5.2.6, tables 5-6 and 5-7:
  https://stuff.mit.edu/afs/sipb/contrib/doc/specs/protocol/acpi/acpi10b.pdf
- Microsoft KB 195218:
  https://www.betaarchive.com/wiki/index.php/Microsoft_KB_Archive/195218
- ACPI 6.5, section 5.2 (later FADT fields):
  https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html
