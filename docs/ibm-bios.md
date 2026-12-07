# IBM PC/AT and PS/2 BIOS compatibility

IBM's September 1991 BIOS interface reference describes INT 15h C0h
(configuration), C1h (EBDA), C2h (pointing devices), C3h (watchdog),
C4h (POS), C7h (memory map), C8h/C9h (processor), CEh/CFh (DMA
arbitration), D1h (DDT) and D4h/D6h (selectable boot).

C1h now rejects absent or out-of-conventional-memory EBDA pointers
and zero or out-of-range size fields, leaving ES unchanged on error.
A DOS-relocated EBDA remains discoverable through the current BDA.

C2h successful disable discards a partial packet. A failed device
self-test is no longer reported as a successful reset. The USB legacy
mouse path maintains reporting state independently of the installed
callback: disable and reset stop callback delivery while reports
continue to drain. Get status returns the enable bit and the correct
default resolution encoding (2 = four counts/mm).
Physical USB sample rate, resolution and scaling negotiation are not
implemented by this change. This is a compatibility projection, not a
new IBM pointing device or USB hardware driver.

C7h is optional and its IBM table distinguishes local, channel, system
and cacheable memory. Do not substitute E820 sizes for unknown hardware
classifications or claim C7h support yet. POS, MCA DMA arbitration,
ABIOS and DDT require actual platform backing and remain unadvertised.
No IBM model identifiers or ROM contents are copied.

Reference: IBM Personal System/2 and Personal Computer BIOS Interface
Technical Reference, September 1991, section 2-IN15, pp. 26-43:
https://manualzz.com/doc/12579779/ibm-personal-system-user-manual
