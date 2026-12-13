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

## Windows 3.x SYSTEM.INI

The Microsoft Windows 3.0/3.1 [386Enh] settings are diagnostic clues,
not firmware configuration inputs. Compare one option at a time:

- SystemROMBreakPoint: resident F000 ROM and VM86 invalid-opcode delivery.
  The firmware supplies a fixed 63 C0 byte pair at F000:F066, outside
  callable entry flow. The final image checker validates both address
  and bytes. Windows searches for 63h, not this symbol; other occurrences
  may be selected, and QEMM/386MAX may still require the option disabled.
- VirtualHDIrq: compare BIOS interrupt processing against the Windows
  virtual hard-disk interrupt handler.
- 32BitDiskAccess (Windows 3.1): compare WDCTRL validation against
  INT 13h AH=08h, IVT 41h/46h FDPT and direct ATA task-file reads.
  Keep translated geometry and the BIOS reserved-cylinder policy
  unchanged until an actual validation-phase failure is reproduced.
- A20EnableCount: Windows/XMS state, not an additional firmware A20 counter.
- EMMExclude, EMMInclude, EMMPageFrame: ROM reservations and UMB/EMS
  mappings; do not claim occupied ranges as RAM.
- SyncTime, TrapTimerPorts: distinguish RTC and PIT emulation.

For a Windows 3.1 test copy, compare WIN /S and WIN /3, then use
WIN /D:S to isolate the ROM breakpoint. Do not force SystemROMBreakPoint
on under an external memory manager. A successful ROM checker is not
a Windows boot or a VM86 exception regression.

## Windows 98 CD startup

On bootable installation media, the CD's initial boot selection and
the Windows 98 Startup Menu are separate from the firmware boot menu.
The first proves initial El Torito execution; the second also exercises
emulated disk reads. DOS CD-ROM support then depends on the guest's
ATAPI/SCSI driver and MSCDEX. Not all Windows 98 discs are bootable.

Check the initial image destination and complete 512-byte sector count
against conventional memory before loading. Use the same conservative
minimum address (0000:7C00) as the alternate-image bootstrap; custom
images below this address are rejected. Publish the emulation packet
only after a complete read. Failed optical reads may leave partial
bytes in the destination, but must not publish new drive metadata.

Compare boot from CD and boot from hard disk, then startup with and
without CD-ROM support on a disposable guest. Keep floppy-emulation
INT 13h reads separate from direct ATAPI driver access.

## MSCDEX and removable-media drivers

MSCDEX is a guest DOS redirector and device-driver interface, not a BIOS
service. Compare the device name in CONFIG.SYS with the /D option in
AUTOEXEC.BAT, then distinguish driver discovery from drive-letter
assignment and filesystem reads. Do not add an INT 2Fh MSCDEX provider
to SeaBIOS or claim support for unimplemented audio hardware.

Exercise TEST UNIT READY, REQUEST SENSE, READ CAPACITY, READ TOC, and
READ(10) independently of El Torito booting. The QEMU transport should
accept the legacy ATAPI TOC selector in CDB byte 9 and the MMC selector
in byte 2 (nonzero MMC format takes precedence). Both IDE/ATAPI and
SCSI CD-ROM paths should describe the same single finalized data session,
with track 1 at LBA 0 or absolute MSF 00:02:00. This is not actual
multisession or CD-audio emulation.

Test the same read-only cooked image through a DOS ATAPI driver and a
SCSI CD driver where available. Repeat with no medium and media change;
confirm sense recovery before testing MSCDEX drive-letter assignment.
Do not modify guest images as part of firmware regression tests.

## SHARE.EXE and file sharing

SHARE.EXE implements DOS sharing and byte-range locking, including
INT 21h AH=3Dh sharing modes and AH=5Ch region locking. These are guest
filesystem contracts, not INT 13h operations. Windows for Workgroups
can use VSHARE.386; Windows 98 protected-mode sharing is distinct from
DOS SHARE and is not an NT file-sharing implementation.

SeaBIOS must report disk errors and conservative partial completion
counts correctly. A PIO transfer must not count the current sector
when its following status is unsuccessful or inconsistent. The prior
confirmed prefix is not a guarantee of physical-media durability.
Keep the existing MBR cache-flush policy; neither a DOS file unlock
nor a BIOS disk reset implies an ATA cache flush.

Test sharing modes and overlapping/nonoverlapping byte-range locks
inside DOS separately from synthetic BIOS transfer fault injection.
Compare reads and writes with SMARTDrive enabled and disabled, using
a disposable disk image. A successful sector transfer is not evidence
that SHARE.EXE's lock tables are correct.

## NET.EXE and DOS networking

Microsoft Network Client 3.0 uses NET.EXE and NDIS driver binding.
PROTOCOL.INI must match the realized adapter resources, not a presumed
IRQ or I/O base. On the ISA NE2000 path, check the fixed resource
records and PCI IRQ reservations before debugging network protocols.
For example, IRQ3 can conflict with COM2, and IRQ9 can conflict with
PIIX ACPI. Do not silently move a fixed ISA jumper.

The DP8390 physical address registers PAR0-PAR5 control destination
address matching (section 10.8). The adapter PROM supplies the initial
station address, but must not override subsequent driver programming.
QEMU's shared NE2000 receive path uses PAR for unicast filtering;
reset initializes PAR from the configured board MAC. This applies
to ISA and PCI NE2000 models, not every Ethernet controller.

Test NET START, then driver binding and a local unicast exchange,
using an isolated test network. A successful BIOS resource check
does not establish that NDIS, SMB, NetBIOS or name resolution works.
Do not implement DOS network services in the BIOS.

## References

- Microsoft Network Client for MS-DOS user guide:
  https://manualzz.com/doc/4119794/microsoft-network-client-ms-dos-user-guide
- National Semiconductor DP8390, section 10.8, physical address registers:
  https://www.alldatasheet.com/html-pdf/8368/NSC/DP8390/1144/28/DP8390.html
- Microsoft KB Q139875, NE2000 resource conflict example:
  https://legacyupdate.net/kb/article/139875/d-link-network-adapter-not-recognized-during-setup


- Microsoft MS-DOS Encyclopedia, system calls (3Dh and 5Ch):
  https://msarchive.pcjs.org/mspl13/msdos/encyclopedia/section5/
- Microsoft KB Q95047, file sharing and locking:
  https://www.betaarchive.com/wiki/index.php/Microsoft_KB_Archive/95047
- Microsoft KB Q82203, SMARTDrive 4.0 design:
  https://jeffpar.github.io/kbarchive/kb/082/Q82203/

- Microsoft MS-DOS CD-ROM Extensions hardware-dependent driver
  specification, archived text:
  https://gist.github.com/abrasive/7a615e6dde0c1da962f9930cc63ee43d
- ATAPI READ TOC legacy and MMC format fields, drive manual:
  https://manuals.plus/m/dd89980c26da9554c4034e94bdfc1b4c4378b577fa5c7a5e129779f997796a23

- Phoenix/IBM El Torito 1.0, sections 4.3 and 5.3:
  https://www.quaxio.com/files/2018/bootable_cd_retro_game_tweet/el_torito.pdf
- Microsoft KB Q221829, Windows 98 installation and CD-ROM support:
  https://legacyupdate.net/kb/article/221829/how-to-install-windows-98-on-a-computer-with-no-operating-system

- Microsoft KB Q83435 and Q83436, Windows 3.1 Resource Kit:
  https://jeffpar.github.io/kbarchive/kb/083/Q83435/
  https://jeffpar.github.io/kbarchive/kb/083/Q83436/
- Microsoft KB Q71264, SystemROMBreakPoint:
  https://www.betaarchive.com/wiki/index.php/Microsoft_KB_Archive/71264
- Microsoft KB Q119674, WDCTRL validation phases:
  https://www.betaarchive.com/wiki/index.php/Microsoft_KB_Archive/119674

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
