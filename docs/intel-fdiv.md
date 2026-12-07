# Intel Pentium FDIV erratum and Windows 9x

Intel's Pentium Processor Specification Update, erratum 23, printed
page 83, identifies five omitted entries in the SRT divider's
quotient-prediction PLA. The affected instructions are FDIV, FDIVP,
FDIVR, FDIVRP, FIDIV, FIDIVR, FPREM, FPREM1, FPTAN and FPATAN.
The divisor patterns are necessary but not sufficient conditions.
The error is data-dependent, not random.

Microsoft KB Q145692 (last reviewed January 27, 1999) documents the
Numeric Data Processor diagnostic in Windows 95 and Windows 98.
Device Manager's diagnostic is not an Intel BIOS extension.
Disabling hardware floating point is a software workaround, not a
microcode repair. Do not confuse Windows 9x VMCPD with Windows NT's
PENTNT utility (KB Q122323).

QEMU's x87 division helpers use SoftFloat, not the original SRT PLA.
Keep the existing correct division semantics and FPU equipment flags.
A CPU signature alone does not establish that a guest exhibits the
FDIV erratum. An optional historical model would need a validated
faulty SRT algorithm, correct exception/rounding behavior, explicit
affected stepping selection and coverage of all documented operations.
Do not inject arbitrary errors or fake the Windows diagnostic.

The QEMU system-TCG regression intel-fdiv.S tests the known ratio
4195835/3145727 with memory, integer, register and pop forms, all
three x87 precision settings and four rounding modes. Its expected
80-bit significands are derived by exact integer division and
rounding. Three existing CPU profiles (Pentium, Pentium MMX,
Pentium III) use the same corrected baseline. This does not
implement the historical fault or alter BIOS runtime behavior.

References:
- Intel Pentium Processor Specification Update, erratum 23,
  printed p. 83:
  https://stuff.mit.edu/afs/sipb/contrib/doc/specs/ic/cpu/x86/pentium-update.pdf#page=92
- Microsoft KB Q145692:
  https://helparchive.huntertur.net/document/43853
- Microsoft KB Q122323:
  https://www.betaarchive.com/wiki/index.php/Microsoft_KB_Archive/122323
- Computational aspects of the Pentium affair:
  https://people.cs.vt.edu/~naren/Courses/CS3414/assignments/pentium.pdf

## Optional firmware POST diagnostic

The opt-in QEMU fw_cfg integer opt/org.seabios/pentium-fdiv-check
(default 0) enables the known 4195835/3145727 sample on an Intel
family-5 BSP that advertises an x87 FPU. This is an original
SeaBIOS diagnostic, not a proprietary Intel BIOS service.

Save CR0 and clear EM/TS temporarily. Preserve the x87 environment
and register stack with 32-bit FNSAVE/FRSTOR, select 53-bit nearest
rounding with masked exceptions, and compare the stored binary64
result against 3ff557541c7c6b43h using integer arithmetic. Restore
the x87 state and CR0 before logging the result. The test runs only
during POST, not from an interrupt or guest runtime service.

A mismatch warns but does not halt boot, clear the INT 11h FPU
presence bit, change CPUID, disable hardware floating point,
or bypass Windows 98's own diagnostic. A pass means only that
the chosen sample was correct; it is not an exhaustive FPU test.
No affected hardware is simulated by this firmware change.

Native x86 tests check the actual arithmetic helper, control word,
status word and stack preservation plus a synthetic mismatching
result. They do not execute privileged CR0 operations or full POST.
