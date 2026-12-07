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
