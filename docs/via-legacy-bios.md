# VIA legacy BIOS compatibility

VIA's Apollo MVP3 datasheet (July 23, 1998) documents the PC98-era
AGP/PCI/ISA platform. The VIA C3 Ezra datasheet (September 2001),
section 1.5, identifies Award, AMI, Phoenix and Insyde BIOS support.
Sections 3.3.2–3.3.4 distinguish CentaurHauls family-6 processors
from other x86 CPUs. Ezra lacks PAE, PSE36, CMOV and APIC support
but advertises standard MTRRs. Linux's historical MTRR initialization
uses a 32-bit fallback for Centaur family 6 when extended leaf
80000008h is absent.

SeaBIOS now applies that vendor/family-specific fallback instead of
assuming a 36-bit MTRR mask. If leaf 80000008h is present, use its
reported physical address width (32–52 bits); reject other values
before changing any MTRR. Preserve the generic 36-bit fallback for
other CPU families. This corrects the mask without introducing new
VIA-specific MSR writes or changing the existing PCI-hole layout.

Add opt-in BIOS_CPU=c3 and c3-2 compiler profiles. The former is
appropriate for earlier C3 generations that lack CMOV; the latter
targets later C3-2 (Nehemiah-class) instruction capabilities. Disable
implicit MMX, SSE, SSE2, 3DNow! and enhanced 3DNow! in both profiles.
Default i386 is unchanged. Compiler profiles are not guest CPU models.

QEMU has VT82C686B and VT8231 southbridge components, but they do not
alone constitute a VIA PC motherboard. A dedicated C3 CPU profile,
VIA-specific feature control MSRs, LongHaul and Apollo northbridge
initialization remain separate emulation work.

Tests exercise actual MTRR setup with mocked CPUID and MSRs, all
256 physical-width encodings, unsupported capabilities and compiler
profile stamping. No performance or physical-hardware claim is made.

References:
- VIA C3 Ezra Processor Datasheet, September 2001, sections 1.5, 3.3:
  https://cdn.hackaday.io/files/1965508409195200/VIA_C3_Ezra_Processor.pdf
- VIA Apollo MVP3, preliminary revision 1.0, July 23, 1998:
  https://www.bitsavers.org/components/viaTechnologies/VT82C598MPV_Apollo_MPV3_199807.pdf
- Linux historical MTRR initialization (Centaur fallback):
  https://android.googlesource.com/kernel/common.git/+/19b68814b1cd60c40546f31f7cc5b7895c0b013b/arch/x86/kernel/cpu/mtrr/mtrr.c
