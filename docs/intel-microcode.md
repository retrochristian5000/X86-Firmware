# Intel microcode compatibility boundary

The Pentium Pro Processor BIOS Writer's Guide (January 1996),
sections 8.3 and 8.4, describes microcode revision verification
and the optional BIOS update interface. QEMU TCG's experimental
x-intel-ucode-signature CPU property models the MSR 8Bh clear,
CPUID.01h and read sequence using the configured synthetic
ucode-rev value. The firmware must not interpret that value as
an authenticated update or as a guarantee of processor errata
fixes. The MSR 79h update trigger does not load real microcode.

INT 15h/AX=D042h is a separate optional storage interface.
Intel requires all its subfunctions if the presence test
succeeds. Leave it unsupported rather than advertise fake update
storage or authentication. No firmware update payloads or host
microcode operations are introduced.

Reference: Intel Pentium Pro Processor BIOS Writer's Guide,
sections 8.3 and 8.4:
https://datasheets.chipdb.org/Intel/x86/Pentium%20Pro/PPPBIOS.PDF
