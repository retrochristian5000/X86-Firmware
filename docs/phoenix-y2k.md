# Phoenix-era Y2K date services

PhoenixBIOS 4.0 User's Manual (2000), printed p. 68, documents
INT 1Ah/AH=04h and 05h with packed BCD century, year, month and day.
Ralf Brown's Interrupt List documents contemporary DR-DOS fixes for
BIOSes that reported 1900 rather than 2000. Do not blindly reinterpret
a valid 1900 date as 2000: historical software may explicitly request it.

The QEMU PC RTC already maintains century 32h and supports binary
calendar storage. Its rtc-test.c covers a century rollover with an
individual register write. SeaBIOS now converts between binary RTC
storage and the BCD date ABI without changing the RTC mode. The date
snapshot includes a stable binary-mode indication. Reject malformed BCD
and invalid Gregorian dates before CMOS writes; 2000 and 2400 are leap
years, 1900 and 2100 are not. Invalid RTC dates return carry set without
publishing partial date registers.

The non-QEMU fallback century remains a BCD software byte. No new
century heuristic, POST repair, RTC time/alarm mode change, application
date rewriting or proprietary Phoenix interrupt is introduced. Tests
compile the actual date handlers with deterministic CMOS mocks for
both QEMU and non-QEMU configurations; they do not execute an actual
guest midnight rollover or certify application Y2K compliance.

References:
- PhoenixBIOS 4.0 User's Manual, 2000, p. 68:
  https://bitsavers.org/pdf/phoenix/PhoenixBIOS_4.0_Users_Manual_2000.pdf#page=72
- RBIL INT 1Ah/AH=04h, contemporary DR-DOS fixes:
  https://www.delorie.com/djgpp/doc/rbinter/id/86/22.html
