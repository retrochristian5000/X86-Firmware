# Phoenix EDD DMA and PCI IDE bus mastering

Phoenix Enhanced Disk Drive Specification 1.1 (January 25, 1995),
printed pages 5-6, sections 2.4.7 and 2.4.9.2, defines the DMA
configuration byte and Fast DMA option bit. The original scan
puts mode in the low nibble and channel in the high nibble;
later EDD drafts describe the opposite layout. Do not populate
either interpretation with invented PCI bus-master mode/channel
values. The firmware currently selects DMA per request, not a
negotiated controller timing mode, so leave the Fast DMA flag clear.

For the existing PCI IDE DMA path, use dedicated 128-byte PRD storage
instead of the live extra stack, require a complete aligned I/O BAR
window for both channels, and read back PCI I/O and bus-master enables.
Do not replace an active or started bus-master engine: fail the
request rather than issuing PIO on the same active channel.
Retain PIO fallback for unsuitable buffers on idle engines.
Log IDENTIFY word 63 and valid word 88 plus the DMA capability bit
to help diagnose actual device-selected modes. No SET FEATURES or
controller timing programming is introduced.

References:
- Phoenix EDD 1.1, original scan, printed pages 5-6:
  https://www.t10.org/ftp/t10/document.95/95-153r0.pdf#page=9
- Intel 82371FB/82371SB PCI ISA IDE Xcelerator, sections 2.7 and 3.4:
  https://www.alldatasheet.com/html-pdf/66091/INTEL/82371SB/10213/78/82371SB.html
  https://www.alldatasheet.com/html-pdf/66091/INTEL/82371SB/12964/99/82371SB.html
