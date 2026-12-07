# AMI-compatible legacy memory query

With CONFIG_AMI_BIOS_EXTENSIONS enabled (default for QEMU), INT 15h
AX=DA88h returns AX=0 and CF clear; CL:BX contains contiguous usable
extended RAM in KiB starting at 1 MiB. CH and unspecified registers
are unchanged. The count is derived from the final legacy E820 projection,
not CMOS capacity or a sum of disjoint RAM ranges.

Other DAxx functions remain unsupported. No AMI firmware identity,
CMOS mutation, flash programming or chipset-specific controls are exposed.

Sources:
- Ralf Brown's Interrupt List, release 61, INT 15h/DA88h:
  https://fd.lod.bz/rbil/interrup/other/15da88.html
- OSDev memory detection, DA88h contiguous-memory semantics:
  https://wiki.osdev.org/How_Do_I_Determine_The_Amount_Of_RAM

This is a compatibility interface for legacy guest software; use by
Windows 98 itself has not been established. E820 remains authoritative.
