# WHP firmware distribution

QEMU's WHP build may consume a precompiled firmware bundle built by the
QEMU repository's GitHub Actions workflow from its exact SeaBIOS gitlink.
The QEMU-side configurations and IDE option ROM are separate source inputs;
a firmware revision alone is not sufficient to identify the bundle.

The release must identify both source revisions, retain the license notices,
and make the corresponding source available alongside the binaries. A local
source build remains supported using this Makefile and the QEMU ROM build
rules. The CT1741 MCU firmware, if distributed, is a separate SDCC output;
it is not linked into the x86 BIOS. User-supplied controller ROM dumps are
never part of this distribution.
