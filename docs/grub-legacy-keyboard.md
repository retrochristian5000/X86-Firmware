# USB keyboard ownership after GRUB/EFI handoff

A SeaBIOS Multiboot payload inherits already-initialized hardware, rather
than starting from a cold reset. The EFI firmware may still own an EHCI,
OHCI or xHCI host controller through its USB legacy/SMM implementation.
Resetting the controller while firmware owns it can interfere with both
keyboard input and DMA.

The USB host drivers now request release of the previous firmware owner
using the appropriate host interface. EHCI and xHCI check their legacy
support capability semaphores; OHCI uses InterruptRouting and
OwnershipChangeRequest. The wait is bounded at one second. Only after
release do the drivers disable inherited legacy SMIs and proceed with host
initialization. A failed request is logged and that controller is skipped
rather than forcibly clearing the previous owner's semaphore.

The EHCI high DMA segment is also initialized after halt/reset, not while
the previous schedule might be running. xHCI checks the legacy-capability
chain and waits for the controller to become ready before operational
writes. Existing PIC/APIC and INT 16h setup is not replaced.

A separate HID defect affected composite USB keyboards: SET_IDLE used
interface zero instead of the boot-keyboard interface selected by
enumeration. SET_IDLE and SET_PROTOCOL now target the same interface.

Tests run the actual controller handoff routines against mocked
registers, including returned ownership, dead, malformed or stuck
controllers, SMI write failure and nonzero HID interface numbers. Hardware
enumeration and end-to-end EFI keyboard input on a physical machine remain
unverified.

References:
- EHCI 1.0, sections 2.1.7–2.1.8:
  https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/ehci-specification-for-usb.pdf
- xHCI, section 7.1:
  https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/extensible-host-controler-interface-usb-xhci.pdf
- OpenHCI 1.0a, ownership-change registers and section 6.5.8;
  Linux's independent PCI host-controller ownership implementation:
  https://github.com/torvalds/linux/blob/master/drivers/usb/host/pci-quirks.c
- USB HID class definition 1.11, SET_IDLE/SET_PROTOCOL:
  https://usb.org/hid
