# OS/2 BIOS memory detection

OS/2 2.11 and initial Warp releases compare INT 15h AH=88h with
AX=E801h's low range. The traditional BIOS "OS Select for DRAM >
64MB" option adjusted AH=88h rather than changing installed RAM.
The OS/2 Museum describes the same dependency in Windows NT 3.1;
this does not imply identical Windows 9x and NT boot paths.

The optional QEMU fw_cfg boolean opt/org.seabios/os2-legacy-memory
is sampled after fw_cfg discovery, default off. AH=88h uses the
existing E801h low range when the high range reports over 768 full
64 KiB blocks (48 MiB above 16 MiB). A reserved hole remains excluded.
At exactly 64 MiB of addressable memory, or below, the original
AH=88h behavior remains. E801h, E881h, 8Ah and E820 are unchanged.
The threshold uses the existing contiguous usable range, not total
installed RAM that might include holes.

IBM PS/2 ABIOS entry services 04h/05h are not advertised on the
ISA/PCI PC platform. Early OS/2 can obtain equivalent ABIOS support
from disk on non-ABIOS systems. Later Warp versions and updates
have different memory-detection paths; do not enable the option
for every release. No OS/2 loader or existing VM image is changed.

Tests exercise actual handlers with fixed maps and a synthetic
read-only 128 MiB boot probe with the setting off and on. This is
not an OS/2 installation or an end-to-end compatibility guarantee.

References:
- OS/2 Museum, Windows NT 3.1 (and OS/2) Memory Detection:
  https://www.os2museum.com/wp/windows-nt-3-1-and-os2-memory-detection/
- EDM/2, CONFIG.SYS other information, New Motherboards:
  https://www.edm2.com/index.php/The_Config.sys_Documentation_Project/Other_Information
- RBIL, INT 15h AH=04h ABIOS system parameter table:
  https://fd.lod.bz/rbil/interrup/bios/1504.html
- SeaBIOS discussion of OS/2 2.11 diskette detection:
  https://www.mail-archive.com/seabios%40seabios.org/msg13457.html
