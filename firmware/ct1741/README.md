# CT1741 DSP firmware prototype

An original, independently compiled MCS-51 program for an experimental
Sound Blaster 16 CT1741 firmware path. This is not Creative's ROM and
does not contain proprietary firmware bytes. It is not a complete
CT1741 replacement.

## Build

Install SDCC with its MCS-51 backend and makebin. From the repository root:

    make -C firmware/ct1741 check
    make -C firmware/ct1741

For an out-of-tree provider build, pass `BUILD_DIR=/absolute/output/path`.
The caller owns that directory; `clean` only removes the default local
`build` directory. The provider may use a fresh output directory to avoid
reusing objects compiled by a different SDCC installation.

The host tests need only a C99 compiler. The MCU build produces
`firmware/ct1741/build/ct1741.bin`, an exactly 8192-byte image, plus
SDCC's Intel HEX and linker reports. The linker is constrained to 8192
bytes of code and 256 bytes of internal RAM. Inspect the linker memory
report for stack headroom when expanding the program. No generated
binary is checked in, and the root SeaBIOS build does not depend on
this directory or on SDCC. The previously added opt-in x86 POST
diagnostic is separate and remains disabled by default.

## Processor and internal interface

Intel 8052: reset at 0000h, 8 KiB program ROM and 256 bytes internal RAM.
The following internal interface is an experimental starting point
based on the independently implemented MAME CT1741 model, not a verified
physical CT1741 pinout:

| MCU address | Direction | Meaning |
| --- | --- | --- |
| SFR P1 (90h), bit 0 | input | Host output latch full |
| SFR P1 (90h), bit 1 | input | Host input latch ready |
| XDATA 0000h | read | Consume host command/parameter byte |
| XDATA 0000h | write | Publish response byte |

The host must clear the output-full flag when consuming a response and
clear input-ready on MCU read; reset must clear both latches and reset
the MCU. The firmware waits rather than overwriting unread responses.
A real implementation needs independently scheduled MCU execution;
the host must not synchronously spin waiting for the MCU. The addresses
above are internal to the DSP, not PC ISA I/O ports.

## Implemented command subset

E3h streams the CT1740 compatibility identification string, including its
terminating NUL, directly from program ROM. F9h consumes one parameter and
returns FFh, 07h or 38h for 0Eh, 0Fh or 37h respectively, and 00h otherwise.
These replies match QEMU's existing compatibility DSP. Bochs documents
E3h and F9h as Windows driver compatibility probes; this is not a claim
that the original CT1741 hardware behavior has been measured.
Reference: https://github.com/bochs-emu/Bochs/blob/master/bochs/iodev/sound/sb16.cc


Reset returns AAh; E0h returns the complement of its parameter; E1h
reports the provisional compatibility version 4.05 in major/minor order;
E4h stores a test byte and E8h reads it back. The version is not a claim
of equivalence to the original Creative 4.05 firmware. The host test
checks response ordering, all 256 identification values, parameter
framing, reset and backpressure. PCM commands now produce hardware actions through the private v1 mailbox below. Known unsupported parameter frames (including ADC) are consumed without performing those operations. Unknown commands remain unsupported.

## Integration boundary

QEMU must supply an 8052 CPU core, program ROM mapping, host latches,
reset wiring and the remaining DMA, IRQ, DAC/ADC and clock interfaces.
Do not point an x86 option-ROM loader at this image. QEMU's experimental CT1741 firmware transport loads and executes this image. Do not enable it by default
or replace the current SB16 implementation before PCM and driver tests
pass. No physical card flashing is supported.

References:
- Intel MCS-51 family hardware: https://www.keil.com/dd/chip/3425.htm
- Creative Sound Blaster Series Hardware Programming Guide, chapters 2 and 6:
  https://pdos.csail.mit.edu/6.828/2018/readings/hardware/SoundBlaster.pdf
- Independent CT1741 model, MAME 0.289:
  https://sources.debian.org/src/mame/0.289%2Bdfsg1-1/src/devices/sound/ct1741.cpp
- SDCC: https://sdcc.sourceforge.net/

## Experimental PCM hardware interface v1

The firmware owns host command framing. XDATA 0101h–0104h holds four
argument bytes; writing 0100h commits one action. This is an invented
internal emulation ABI, not a Creative register map. The card supplies
DMA, sample conversion, speaker control and IRQ acknowledgement. Actions:
1 rate (big-endian), 2 time constant, 3 legacy block length (little-endian
minus one), 4 PCM start (command, mode, length low, length high),
5 legacy start (command, length low, length high), 6 DMA control
(command), 7 speaker (0/1), 8 test IRQ (0=8-bit, 1=16-bit), 9 DMA identification byte.
Playback supports B0/B2/B4/B6 and C0/C2/C4/C6, legacy 14h/1Ch/90h/91h,
40h/41h/48h and pause/resume/exit commands. Capture, ADPCM and cycle-accurate timers remain unimplemented. Command 80h
now publishes action 11, with the little-endian sampling-period count minus
one in arguments 0 and 1. The board schedules an 8-bit DSP completion IRQ
using virtual time, without a DMA transfer. This implements the timing
notification for an idle DAC; interactions with active PCM and audible
silence insertion are not yet modeled. See Creative's guide, chapter 6,
command 80h. Older QEMU builds do not implement this additional action.

### DMA identification (E2h)

The MCU computes a cumulative eight-bit response, initialized to AAh,
using XOR masks 96h, A5h, 69h, 5Ah in repeating order. Reset restarts
this sequence. The response is committed as action 9 with argument 0;
no host data-port reply or audio IRQ is generated. The board transfers
one byte on the configured low ISA DMA channel, subject to its DMA
controller. This is an extension of the private v1 mailbox, not a
physical CT1741 register definition. Compatibility reference (undocumented
command): https://dosbox-x.com/doxygen/html/sblaster_8cpp_source.html .
Physical CT1741 verification is still needed.

### Direct DAC playback and host command completion

Command 10h consumes one unsigned eight-bit sample and publishes mailbox
action 10 (argument 0). The host controls the sample cadence; this is
not a DMA transfer and generates no DMA request or IRQ. The hardware
holds the value until the next direct sample, DMA playback or reset.
The existing sample rate commands do not control direct-DAC cadence.

The optional v1 completion extension uses XDATA 0105h: firmware writes
A5h once after initialization to advertise the handshake, then writes
00h after each accepted input byte has been processed and any hardware
action has been committed. This lets the board report busy until the
command byte is actually processed, rather than just fetched. Old ROMs
that do not advertise the extension retain their old latch behavior.

### Non-UART SB-MIDI output (38h)

Command 38h consumes exactly one raw MIDI byte and commits mailbox action
12 with that byte in argument 0. It neither changes MPU-401 UART mode nor
produces a DSP response or PCM interrupt. QEMU must implement the action,
serial transmission and write-buffer backpressure. Reset discards partial
commands and unconsumed actions. This extends the private v1 ABI; older QEMU
hosts cannot deliver action 12. See Creative's Hardware Programming Guide,
chapter 6, command 38h (p. 6-14):
https://pdos.csail.mit.edu/6.1810/2017/readings/hardware/SoundBlaster.pdf

### Polled SB-MIDI input (30h)

Command 30h enables non-UART input through mailbox action 13, with no
parameters or immediate reply. The MCU polls XDATA 0106h: A5h indicates
a completed MIDI byte, while other values mean unavailable (including
FFh from an older host). Reading 0107h consumes that byte. The firmware
publishes it through the normal host output latch, only when that latch
is empty and no command or response is pending. The host supplies serial
timing and input routing. Repeating 30h is idempotent; DSP reset disables
polling. The guide does not specify how to arbitrate simultaneous MPU
and SB-MIDI input; see the QEMU integration policy. No MIDI IRQ or
UART command reinterpretation is introduced. Reference: Creative Sound Blaster Series Hardware
Programming Guide, pp. 5-4 and 6-11:
https://www.scs.stanford.edu/05au-cs240c/lab/hardware/SoundBlaster.pdf

### Timestamped polled UART MIDI I/O (36h)

Command 36h commits action 14 and switches subsequent DSP writes to raw
MIDI output. The MCU reads the reserved receive byte's timestamp from
XDATA 0108h–010Ah (low to high) before consuming 0107h. It publishes the
four-byte record through 010Ch–010Fh, with the final write committing the
whole record. Host UART exit uses 010Bh (read A5h request, write 00h ack),
clears the pending command and response, and returns AAh without resetting
saved speaker, test register or DMA identification parameters. The prior
non-UART polling state is retained. Machine reset still resets the MCU.
The host supplies a wrapping 24-bit millisecond timestamp measured from
mode entry at serial-frame completion; the epoch is a provisional choice.
No MIDI interrupt is generated. See Creative Hardware Programming Guide,
pp. 5-3–5-4 and 6-12–6-13. This requires a host supporting action 14 and
the additional mailbox addresses.

### Polled UART MIDI I/O (34h)

Command 34h commits action 15 without a parameter or immediate reply.
Like 36h, it switches writes to raw MIDI and uses the warm UART exit
handshake at 010Bh. Unlike 36h, each receive frame publishes just one
byte from 0107h to the existing host output latch; it never accesses
the timestamp or four-byte packet registers. Reads use polling, with no
MIDI IRQ. The original DSP polling mode and saved parameters are restored
on UART exit. Machine reset clears the entire command state. All supported UART
modes share the raw transmit path and the output-latch backpressure rules.
See Creative Hardware Programming Guide, pp. 5-3–5-4 and 6-12:
https://ardent-tool.com/sound/Sound_Blaster_HW_Programming_Guide_1st.pdf

### Interrupt-driven UART MIDI I/O (35h)

Command 35h commits action 16 and selects the same one-byte receive and
raw transmit paths as 34h. The hardware asserts the SB-MIDI interrupt
when the MCU publishes a receive byte, not when a host backend queues it.
The guest acknowledges via DSP base+0Eh; reading the data latch does not
acknowledge it. No timestamp or MPU-401 IRQ is generated. UART exit uses
the existing warm-reset handshake and discards pending MIDI data and its
interrupt, preserving the saved DSP parameters. See Creative Sound Blaster
Series Hardware Programming Guide, pp. 2-5, 5-4 and 6-12:
https://www.scs.stanford.edu/05au-cs240c/lab/hardware/SoundBlaster.pdf

### Interrupt mode MIDI input (31h)

Command 31h toggles non-UART receive interrupts. Action 17 carries one
argument: 1 enables input and 0 disables it. Unlike UART mode, writes
remain DSP commands and parameters, including 38h output. The MCU
publishes completed input at XDATA 0110h, rather than the normal reply
address, so DSP command responses never raise a MIDI interrupt. P1 bit 2
identifies an unread 31h MIDI byte; the MCU may still accept a command
when that byte occupies the output latch, provided no command response
is pending. The host must clear this latch and its IRQ when disabling
31h or switching receive mode. The prior receive mode is retained on
warm UART exit. A full DSP reset disables input. As an emulation policy,
30h replaces 31h and 31h replaces 30h; a second 31h disables reception
rather than restoring polling. See Creative's Hardware Programming
Guide, pp. 2-5, 5-4 and 6-12.

### Timestamped interrupt-driven UART MIDI I/O (37h)

Command 37h commits action 18 and combines the 36h four-byte receive
record with the 35h receive interrupt. There is no new mailbox address:
010Ch–010Fh publish the timestamp (low, middle, high) and raw MIDI byte.
The host asserts the DSP interrupt only on a complete packet commit, not
on individual timestamp writes. The DSP data port drains the four bytes;
the normal base+0Eh acknowledgement clears the shared 8-bit IRQ latch.
UART writes remain raw MIDI, and warm UART exit restores the saved mode
and parameters while discarding pending UART data. The 24-bit timestamp
origin and scheduling policy are inherited from 36h. Interrupt coalescing
when the guest fails to acknowledge is not a claim of cycle accuracy.
Reference: Creative Hardware Programming Guide, p. 6-13:
https://pdos.csail.mit.edu/6.828/2018/readings/hardware/SoundBlaster.pdf
