This page describes the process of obtaining diagnostic information
from SeaBIOS and for reporting problems.

Diagnostic information
======================

SeaBIOS has the ability to output diagnostic messages. This is
implemented in the code via calls to the "dprintf()" C function.

Severity labels
---------------

In the WHP X86-Firmware fork, `warn_printf()` and `error_printf()` add
`WARNING:` and `ERROR:` prefixes using the existing debug output path
at level 1. Recoverable failures or degraded operation are warnings;
a rejected operation is an error. `panic()` prefixes its existing
halt diagnostic with `FATAL:`. Ordinary POST milestones and optional
probe misses remain ordinary debug messages. Existing invalid-parameter
and unimplemented-service register dumps retain their verbosity gates.
A debug level of zero still disables these diagnostics.

These are firmware-generated text labels, not separate host log
categories. QEMU's debugcon, serial and coreboot transports remain
unchanged. An error label does not itself stop POST; only the existing
fatal path halts execution.

On QEMU these messages are written to a special debug port. One can
view these messages by adding '-chardev stdio,id=seabios -device
isa-debugcon,iobase=0x402,chardev=seabios' to the QEMU command line.
Once this is done, one should see status messages on the console.

On coreboot these messages are generally written to the "cbmem"
console (CONFIG_DEBUG_COREBOOT). If SeaBIOS launches a Linux operating
system, one can obtain the cbmem tool from the coreboot repository and
run "cbmem -c" to view the SeaBIOS diagnostic messages.

Additionally, if a serial port is available, one may compile SeaBIOS
to send the diagnostic messages to the serial port. See the SeaBIOS
CONFIG_DEBUG_SERIAL option.

Trouble reporting
=================

If you are experiencing problems with SeaBIOS, it's useful to increase
the debugging level. This is done by running "make menuconfig" and
setting CONFIG_DEBUG_LEVEL to a higher value. A debug level of 8 will
show a lot of diagnostic information without flooding the serial port
(levels above 8 will frequently cause too much data).

To report an issue, please collect the serial boot log with SeaBIOS
set to a debug level of 8 and forward the full log along with a
description of the problem to the SeaBIOS [mailing
list](Mailinglist.md).

Opt-in QEMU guest-memory footprint report
=========================================

For the WHP X86-Firmware fork, enable a one-time firmware allocation report
at the **end** of POST, after unused high-memory pages have been returned:

```
qemu-system-i386 -m 64M -bios out/bios.bin \
    -fw_cfg name=opt/org.seabios/whp-memory-report,string=1 \
    -chardev file,id=seabios,path=seabios-memory.log \
    -device isa-debugcon,iobase=0x402,chardev=seabios
```

The `WHP SeaBIOS memory:` messages identify the conventional memory
limit (KiB), EBDA size (KiB), tracked permanent allocations in the
low, F-segment and high zones (bytes), and the whole pages returned
from the high zone (bytes). They also identify whether the low zone
uses upper/option-ROM space or conventional RAM. The option's **presence**
enables the diagnostic; no additional SeaBIOS allocations or E820
reservations are made for reporting.

This is an allocator footprint, **not** the total QEMU process RSS and
not the total unavailable guest RAM. Static BIOS/F-segment contents,
PCI MMIO/option ROM address holes, ACPI/NVS reservations, and temporary
allocations are not all represented by the dynamic-zone totals. The
ordinary SeaBIOS E820 debug listing at level 1 provides the final
guest memory map. Compare identical machine types, `-m` values,
attached devices and boot media before attributing a change to
firmware. `CONFIG_MALLOC_UPPERMEMORY` must not be disabled just to
reduce ROM-space usage: doing so can consume conventional memory
needed by DOS applications. A report by itself does not modify
the firmware memory policy.

Extended QEMU POST self-test
===========================

SeaBIOS already performs a real POST: legacy interrupt and data-area
initialization, DMA/PIC/timer setup, virtual device discovery, VGA and option
ROM execution, and boot preparation. A fast virtual POST normally trusts the
RAM map provided by QEMU. For an **active** memory check, the WHP fork offers
an explicitly requested extended POST:

```
qemu-system-i386 -m 64M -bios out/bios.bin \
    -fw_cfg name=opt/org.seabios/whp-extended-post,string=1 \
    -chardev file,id=seabios,path=seabios-post.log \
    -device isa-debugcon,iobase=0x402,chardev=seabios
```

With this option, SeaBIOS checks that the E820 map is sorted, has no
overlaps/overflow/zero-size entries and contains RAM; checks the BIOS Data
Area conventional-memory limit and the Extended BIOS Data Area boundary
and reservation; then performs two independent read/write pattern passes,
plus walking-one and walking-zero bit tests, on a freshly allocated
**4 KiB temporary RAM buffer**. It frees the buffer before boot. On a
failure the firmware prints `WHP POST FAIL` and halts before the boot
interrupt; on success it prints `WHP extended POST: ... PASS`. This
option is QEMU-specific and disabled during normal boots.

These tests *exercise real RAM reads and writes* inside the emulator but
do **not** verify every byte of guest RAM, a physical memory module,
CPU silicon, or every emulated device. The normal initialization of
PCI, storage, keyboard, timer and display remains controlled by the
hardware configuration; a missing optional device is not incorrectly
classified as a POST failure. Use the existing memory-footprint option
(`whp-memory-report`) independently when investigating RAM consumption.
Do not replace these active tests with a cosmetic full-screen POST
counting animation.

Timing debug messages
=====================

The SeaBIOS repository has a tool (**scripts/readserial.py**) that can
timestamp each diagnostic message produced. The timestamps can provide
some additional information on how long internal processes take. It
also provides a simple profiling mechanism.

The tool can be used on coreboot builds that have diagnostic messages
sent to a serial port. Make sure SeaBIOS is configured with
CONFIG_DEBUG_SERIAL and run the following on the host receiving serial
output:

`/path/to/seabios/scripts/readserial.py /dev/ttyS0 115200`

Update the above command with the appropriate serial device and baud
rate.

The tool can also timestamp the messages from the QEMU debug port. To
use with QEMU run the following:

```
mkfifo qemudebugpipe
qemu -chardev pipe,path=qemudebugpipe,id=seabios -device isa-debugcon,iobase=0x402,chardev=seabios ...
```

And then in another session:

`/path/to/seabios/scripts/readserial.py -nf qemudebugpipe`

The mkfifo command only needs to be run once to create the pipe file.

When readserial.py is running, it shows a timestamp with millisecond
precision of the amount of time since the start of the log. If one
presses the "enter" key in the readserial.py session it will add a
blank line to the screen and also reset the time back to zero. The
readserial.py program also keeps a log of all output in files that
look like "seriallog-YYYYMMDD_HHMMSS.log".

Debugging with gdb on QEMU
==========================

One can use gdb with QEMU to debug system images. To do this, add '-s
-S' to the QEMU command line. For example:

`qemu -bios out/bios.bin -fda myfdimage.img -s -S`

Then, in another session, run gdb with either out/rom16.o (to debug
bios 16bit code) or out/rom.o (to debug bios 32bit code). For example:

`gdb out/rom16.o`

Once in gdb, use the command `target remote localhost:1234` to have
gdb connect to QEMU. See the QEMU documentation for more information
on using gdb and QEMU in this mode.

When debugging 16bit code it is necessary to load the 16bit symbols
twice in order for gdb to properly handle break points.  To do this,
run the following command `objcopy --adjust-vma 0xf0000 out/rom16.o
rom16offset.o` and then run the following in gdb:

```
set architecture i8086
add-symbol-file rom16offset.o 0
```

To debug a VGA BIOS image, run `gdb out/vgarom.o`, create a
vgaromoffset.o file with offset 0xc0000, add use the gdb
command `add-symbol-file out/vgaromoffset.o 0` to load the 16bit VGA
BIOS symbols twice.

If debugging the 32bit SeaBIOS initialization code with gdb, note that
SeaBIOS does self relocation by default. This relocation will alter
the location of initialization code symbols. Disable
CONFIG_RELOCATE_INIT to prevent SeaBIOS from doing this.

WHP differential boot diagnosis
================================

Record the QEMU commit, firmware gitlink and built BIOS/option ROM hashes,
compiler and linker versions, firmware configuration, CPU and machine type,
and complete launch arguments before changing code. Compare upstream QEMU
and SeaBIOS with each fork independently, keeping the other inputs fixed.
Do not assume a successful build or a mocked handoff proves a boot.

The existing real-mode probe creates temporary synthetic media and verifies
floppy and IDE boot plus BIOS interrupt behavior. Run it with no VGA first,
then with standard VGA and Cirrus VGA, using the same QEMU and BIOS:

```
python3 scripts/test-dos-stack.py --qemu qemu-system-i386 --bios out/bios.bin
python3 scripts/test-dos-stack.py --qemu qemu-system-i386 --bios out/bios.bin --vga std
python3 scripts/test-dos-stack.py --qemu qemu-system-i386 --bios out/bios.bin --vga cirrus
```

By default the VGA-enabled tests use the ROM selected by QEMU. To isolate
an independently built matching VGA ROM, pass `--vgabios PATH` with
`--vga std` or `--vga cirrus`. The `--data-dir` option selects QEMU data
files when needed. Keep the display headless: `-display none` does not
remove the VGA device. On failure the probe prints the device mode,
boot medium, exit/timeout information and final 8 KiB of firmware debug
output. The probe does not modify existing guest disks.

For a reproducible failure, capture a complete firmware log and compare
CPU state, ROM bytes and memory mappings at the earliest divergent stage:
reset, POST, shadowing, option ROM, INT 19h or boot entry. Do not change
compiler flags, ROM layout and emulated hardware simultaneously. A passing
probe covers only its tested configuration, not every guest OS or device.

INT 10h text console verification
----------------------------------

The system BIOS initially installs an IRET-only INT 10h vector. The VGA
option ROM must install its handler before the console can display text.
With debug output enabled, the text console reports the mode, columns
and page returned by AH=0Fh after requesting mode 03h. A mismatch is a
warning, not a successful mode change. The VGA BIOS also reports failed
legacy mode-set operations without changing the legacy register ABI.

Run the guest text probe using either VGA device:

```
python3 scripts/test-dos-stack.py --bios out/bios.bin --vga std --int10
python3 scripts/test-dos-stack.py --bios out/bios.bin --vga cirrus --int10
```

The probe checks mode query (M), cursor (C), character/attribute write and
readback (W), teletype (T), character-only write (A), and window clear (S).
It checks real text memory at B800:00A4 as well as interrupt responses.
A failing stage emits its letter; P denotes success. The probe does not
verify glyph rendering or the VGA font plane; inspect those independently
if video memory is correct but the display remains blank. Use --vgabios
with the matching built option ROM to test the fork rather than the ROM
bundled with the host QEMU.

GD5446 legacy mode switchback
---------------------------

The GD5446 extended-control register SR17 selects the MMIO window and
its enable state. Before returning to a standard VGA mode, the Cirrus
firmware clears bits 6 and 2 while retaining other register fields.
This avoids carrying the extended MMIO configuration into legacy VGA
text-memory setup. The same cleanup applies to GD5446 revisions A and B;
CR27 identifies the family, not the board revision. See Cirrus Logic,
*CL-GD5446 Technical Reference Manual*, second edition, November 1996,
sections 8.2, 8.13 and 8.36:
https://vgamuseum.info/images/doc/cirrus/cl-gd5446technical.pdf

The GD5446B palette regression also checks the transition from an
extended mode with MMIO enabled to mode 03h, verifies SR17 readback and
checks the first text cell at B800:0000. This complements the POST and
rendered-screen integration test; it does not prove the cause of a
cold-boot stall.

VGA font aperture addressing
---------------------------

VGA font data is addressed through plane 2 at A000:0000. Each of the
eight font blocks occupies 8 KiB, with 256 slots of 32 bytes each.
The block selector follows VGA hardware order rather than increasing
physical offsets. Reject requests crossing the selected block or
exceeding a 32-byte glyph height before changing plane access. A rejected
custom font load must not change the character height (INT 10h AX=1110h).
The INT 10h text probe now also compares the loaded letter A in plane 2
with the ROM font returned by AX=1130h/BH=06h (stage G).
This distinguishes glyph storage errors from text-cell addressing errors.

256 KiB cold POST mapping
------------------------

QEMU maps the entire system ROM below 4 GiB but initially aliases only
its last 128 KiB at E0000-FFFFF. A linked payload that starts below E0000
requires shadow RAM before any C POST helpers can reference that region.
On the normal cold reset path, the protected-mode assembly trampoline
checks the high alias and supported Intel host bridge, enables the
necessary C/D-segment PAM pairs, and copies the lower linked payload.
The regular C shadow routine then handles the rest of the BIOS and POST.
The linker exports the actual payload start, not the padded file size.
Explicit 128 KiB builds retain their original entry path. Other chipsets
and missing high aliases retain the existing C entry path; they are not
claimed to support large payloads by this change.

The synthetic early-shadow test forces a payload below E0000, and smoke
CI builds a fixed 256 KiB ROM rather than silently accepting an auto-sized
128 KiB image. Compare both ROMs with the same compiler, VGA ROM and machine.

ACPI table relocation bounds
----------------------------

The QEMU fw_cfg table loader applies ADD_POINTER to a little-endian
offset within a source blob, not an arbitrary physical address. Both
ADD_POINTER and WRITE_POINTER now require the target to be inside the
allocated source blob, below 4 GiB, and representable in the destination
field (1, 2, 4 or 8 bytes). ADD_CHECKSUM requires its checksum byte to
lie within the specified nonempty range. Duplicate ALLOCATE commands
are rejected. A WRITE_POINTER resume record is allocated before sending
the address to QEMU.

These checks match the producer contract in QEMU's
hw/acpi/bios-linker-loader.c. Invalid commands use the existing warning
path without applying the rejected fixup. This is per-command validation,
not transactional rollback of previously applied loader commands.

ACPI root table address bounds
------------------------------

SeaBIOS retains the address and size of QEMU's etc/acpi/tables allocation
after the firmware table loader releases its temporary bookkeeping.
RSDT, XSDT and common-header table lookups then check that both the header
and the full declared length fit in that allocation before checksumming.
XSDT entries are decoded without assuming eight-byte alignment or
truncating addresses above 4 GiB. The firmware still falls back to RSDT
for legacy or inaccessible XSDT entries. When no QEMU table allocation
is known, the existing physical address-space check remains in place;
this does not validate external platform memory ownership.

See ACPI Specification 6.5, sections 5.2.6 through 5.2.8:
https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html
and QEMU's hw/i386/acpi-build.c and include/hw/acpi/aml-build.h.
