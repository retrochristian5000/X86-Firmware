# Phoenix big-memory services and DOS memory managers

PhoenixBIOS 4.0 Programmer's Guide, printed pages 44-45, documents
AH=8Ah and AX=E881h alongside E801h and E820h. E881h is the
32-bit-register version of E801h. AH=8Ah returns DX:AX in KiB
above 1 MiB, as also recorded in RBIL.

The firmware now implements both read-only queries using the
existing contiguous RAM projections from the finalized E820 map.
E881h writes all 32 bits of EAX/EBX/ECX/EDX, unlike E801h which
retains the existing 16-bit calling convention. The two ranges
are independent; a 15-16 MiB ISA hole is not counted as usable RAM.
AH=8Ah stops at the first hole and reports the contiguous range
from 1 MiB. Both queries deliberately retain the existing below-4-GiB
limit; E820 remains the authoritative full physical map.
No new protected-mode entry point is introduced.

Microsoft KB 78557 documents upper-memory conflicts involving
EMM386 and hardware adapter regions. The FreeDOS Jemm README
documents an E801 detection option; this is not evidence that
Microsoft EMM386 uses E881h or AH=8Ah. Phoenix's manual associates
E881h with NT 3.1 and OS/2. These additions improve the historical
memory-query surface; they do not implement EMS, VCPI or XMS,
change UMB mappings, or establish Windows 98 compatibility.

References:
- PhoenixBIOS 4.0 Programmer's Guide, pp. 44-45:
  https://git.edu-9.de/sbosse/basekernel/raw/commit/fb91940f200b3e5bf3192552f17a1cc17a73062c/doc/phoenix-bios.pdf#page=44
- RBIL E881h and AH=8Ah:
  https://fd.lod.bz/rbil/interrup/bios_vendor/15e881.html
  https://fd.lod.bz/rbil/interrup/bios_vendor/158a.html
- Microsoft KB 78557:
  https://www.betaarchive.com/wiki/index.php/Microsoft_KB_Archive/78557
- FreeDOS Jemm:
  https://github.com/FDOS/emm386/blob/master/Readme.txt
