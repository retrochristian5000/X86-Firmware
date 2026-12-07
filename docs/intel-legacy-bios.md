# Intel legacy BIOS initialization

Intel's Pentium Pro Processor BIOS Writer's Guide, version 2.0
(January 1996), chapters 3–4, describes MTRR initialization and
consistent cache-type configuration across bootstrap and auxiliary
processors. Section 4.1 and the preceding chapter introduction
require identical MTRR state on all processors.

SeaBIOS records the BSP's ordered MSR writes and replays them on APs
and resume. The former 32-entry array could truncate this sequence:
one disable, eleven fixed registers, two writes per variable pair
to clear them, two writes to program the PCI hole, one final enable.
Eight pairs require 31 entries; ten require 35, before any
feature-control write. A truncated sequence can leave APs with
MTRRs disabled while the BSP has them enabled.

The array now has 96 entries, enough for the complete existing
sequence with up to 40 variable pairs plus feature control.
40 is an address-space safety bound for the current register
layout (the next pair would alias fixed MTRR 250h), not a claim
that Intel ships processors with that many pairs. Preflight the
whole sequence before any MTRR changes. Preserve the exact ordered
writes, including repeated registers. If the array is full,
wrmsr_smp must not apply a BSP-only write. No changes to cache-type
policy, CPUID model definitions, AP start timing, or microcode.

Regression coverage extends the existing VIA physical-width test
to use the actual SMP recording/replay functions, with 1–40 pairs,
overflow, invalid counts, and prior log occupancy. Also restore the
missing diagnostic stub in the existing optical/floppy DMA test.

Reference: Intel Pentium Pro Processor BIOS Writer's Guide,
version 2.0, January 1996, sections 3.2–3.4 and chapter 4:
https://datasheets.chipdb.org/Intel/x86/Pentium%20Pro/PPPBIOS.PDF
