# DOS and Windows 98 memory-manager compatibility

This is a firmware and emulator compatibility checklist, not an
implementation of Microsoft's guest drivers. Windows 98 is a Windows 9x
target, not an NT target.

## Guest components and hardware contracts

| Guest file | Contract to verify |
| --- | --- |
| IO.SYS | BIOS disk services, conventional memory and boot handoff |
| HIMEM.SYS | A20 gating, high memory area, extended-memory reporting |
| EMM386.EXE | VM86, paging, upper-memory discovery, EMS page-frame placement |
| VMM32.VXD | Protected-mode transition, exceptions, paging and interrupt delivery |
| ESDI_506.PDR | ATA register, interrupt and DMA behavior |
| VCOMM.VXD | UART registers and interrupt delivery |
| CONFIGMG.VXD | PCI, ISA and Plug and Play resources |

EMM386 uses guest-managed page mappings; it is not a BIOS EMS service.
Do not advertise all of the C0000-EFFFF region as usable RAM. Video ROM,
adapter ROMs, firmware allocations and chipset decode take precedence.
An EMS page frame normally requires four contiguous 16 KiB pages.
Keep firmware runtime memory protected from guest allocation, including
the ROM marker for upper-memory allocations. Test NOEMS separately from
RAM mode, which also requests EMS.

## Existing firmware paths

- src/system.c: INT 15h AX=2400/2401/2402/2403, AH=88h,
  AX=E801h, EAX=E820h.
- src/x86.h: A20 fast-gate port access.
- src/malloc.c: EBDA, legacy contiguous memory reporting and option ROM
  reservations.
- src/fw/shadow.c and src/fw/shadow-umb.h: chipset PAM granularity and
  firmware shadow policy.
- CONFIG_MALLOC_UPPERMEMORY and CONFIG_WRITABLE_UPPERMEMORY:
  distinct allocation and decode policies. Neither enables EMS.

## Regression order

1. Run scripts/test-a20-hma.py against the built firmware and QEMU:

       python3 scripts/test-a20-hma.py --qemu /path/to/qemu-system-i386 --bios /path/to/bios.bin

   Use GNU-compatible as/ld (override with --assembler and --linker).
   The synthetic read-only floppy checks INT 15h A20 status against
   actual aliasing of 0000:7000 and FFFF:7010, then verifies that
   disabling and re-enabling A20 preserves the distinct high word.
   No Windows files or existing disk images are used. Exit status 33
   from QEMU is the pass signal.
2. Compare INT 12h, BDA/EBDA and E820 reservations, and verify that
   legacy extended-memory calls do not report across a hole.
3. Inspect PAM state and ROM signatures for the selected VGA and
   adapter set. Do not infer available UMBs solely from E820.
4. On a user-authorized Windows 98 test copy, compare HIMEM only,
   EMM386 NOEMS, and EMM386 RAM configurations with MEM /C /P and
   EMM386 reports. A missing EMS page frame is not by itself a crash.
5. If firmware probes pass but EMM386 fails, isolate x86 paging, VM86,
   interrupt and A20/TLB behavior under TCG. Keep Windows protected-mode
   startup as a separate test.

The A20 probe covers real-mode BIOS calls, not the XMS or EMS APIs,
keyboard-controller A20 interactions, or VM86 execution. Those need
separate tests. No compatibility success is implied by this checklist.

## Qualitas 386MAX

386MAX is a separate guest memory manager, not a BIOS EMS implementation.
Original versions can infer EISA DMA from a PCI BIOS, which is incorrect
for PIIX. In particular, NOWIN3 and DEVICEHIGH from floppy can expose
DMA buffers or UMB backing pages above 16 MiB. Use NOEISADMA to constrain
the dedicated DMA buffer; do not assume it constrains all UMB mappings.
For a conservative baseline omit NOWIN3 and compare floppy and IDE
boots at 16 and 32 MiB. Do not widen PIIX DMA to accommodate this guest
assumption. VDS and paging behavior require actual guest testing.

The existing synthetic floppy DMA regression now runs with 16 and 32
MiB. It checks firmware transfers and cleanup, not 386MAX or VDS itself.

## Quarterdeck QEMM

QEMM's Stealth ROM and UMB mappings can change the relationship between
linear and physical addresses. In QEMM 97, a reported floppy failure
was caused by a different BIOS unmasking the same DMA channel twice:
QEMM translated the address twice. SeaBIOS currently masks channel 2
during setup, unmasks it once and masks it on completion. Do not add
a second unmask or silently change ISA DMA to use linear addresses.

The optional ATA bus-master path does not implement VDS address
locking or translation. When a guest advertises VDS at BDA 40:7Bh
bit 5, use CPU-driven PIO instead of building PRDs from linear
addresses. A running bus-master engine still returns a controller
error; PIO is not safe in that case. The BIOS does not set the VDS
presence flag or implement the guest's INT 4Bh provider.

Test QEMM with Stealth disabled before enabling Stealth, and compare
conventional versus UMB disk buffers, floppy versus IDE and ATA DMA
enabled versus disabled. A synthetic policy test is not a QEMM boot.

## References

- OS/2 Museum, 386 Memory Managers and DMA (2014-09-12):
  https://www.os2museum.com/wp/386-memory-managers-and-dma/
- Microsoft KB Q63937, VDS DMA example:
  https://www.infania.net/misc/kbarchive/kb/063/Q63937/index.html
- DJGPP FAQ 18.13, detecting VDS at BDA 40:7Bh:
  https://delorie.delorie.com/djgpp/v2faq/faq18_13.html
- OS/2 Museum, 386MAX and EISA DMA (2023-09-28):
  https://www.os2museum.com/wp/386max-and-eisa-dma/
- Original 386MAX source (separate GPLv3 project):
  https://github.com/sudleyplace/386MAX
- Microsoft KB Q78557, EMM386 Troubleshooting and Technical Information:
  https://jeffpar.github.io/kbarchive/kb/078/Q78557/
- Microsoft KB Q95555, Overview of Memory-Management Functionality in MS-DOS:
  https://jeffpar.github.io/kbarchive/kb/095/Q95555/
- SeaBIOS memory layout: [Memory_Model.md](Memory_Model.md).
