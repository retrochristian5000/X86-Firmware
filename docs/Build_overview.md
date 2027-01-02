The SeaBIOS code can be built using standard GNU tools. A recent Linux
distribution should be able to build SeaBIOS using the standard
compiler tools.

Building SeaBIOS
================

First, [obtain the code](Download.md). SeaBIOS can be compiled for
several different build targets. It is also possible to configure
additional compile time options - run **make menuconfig** to do this.

The standalone launcher is also available from the SeaBIOS checkout:

```sh
./build.sh menuconfig                        # host UI only
./build.sh build                             # build current configuration
./build.sh configure-build -j2               # configure, then build
./build.sh olddefconfig                       # noninteractive configuration
./build.sh update                            # Git update only
./build.sh help
```

A clean standalone Git branch automatically fetches its configured upstream
and fast-forwards before configuration or building. It never rebases,
stashes, overwrites ignored local files, changes branches, or moves the
QEMU submodule pin. Detached checkouts, branches without an upstream,
dirty tracked files and release tarballs preserve their existing source.
If fetching or safely fast-forwarding fails the build stops; use
`SEABIOS_AUTO_PULL=0 ./build.sh build` to explicitly build local sources
offline. CI sets this option to preserve its exact tested revision.

It uses GNU Make and keeps host tools separate from firmware tools.
On macOS or a non-x86 host, install or build an x86 ELF cross-toolchain
separately and put it on PATH, or specify its prefix, for example
`./build.sh build CROSS_PREFIX=i686-elf-`. Explicit tool selections are
respected, and the Makefile still checks the actual firmware ABI.
The launcher never installs packages or downloads prebuilt ROMs.

The configuration menu is a native host program, not x86 firmware.
On macOS it can use the active Apple SDK curses library even when no
Homebrew ncurses or pkg-config entry exists. Curses packages are
compile/link-probed as matched header/library pairs; an incompatible
installed package does not mask a usable SDK. `HOST_CURSES_CFLAGS`
and `HOST_CURSES_LIBS` explicitly select another pair.
For example, with Xcode Command Line Tools:

```sh
make HOSTCC=clang PKG_CONFIG=false menuconfig
# Keep a separate configuration outside the build output directory:
make HOSTCC=clang OUT=out-custom/ KCONFIG_CONFIG=.config-custom menuconfig
```

Use a Terminal window at least 80 columns by 19 rows. Actual terminal
dimensions take priority over stale inherited LINES and COLUMNS.
Return and keypad Enter select consistently. Escape cancellation retains
queued typing and resize events. Ctrl-C is handled outside the signal
handler, and terminal disconnection exits without saving or spinning.
Cancelling the save dialog returns to the existing curses screen.
For noninteractive builds,
`make olddefconfig` does not require curses or a firmware compiler.
Relative `KCONFIG_CONFIG` paths are interpreted relative to the source
directory, not `OUT`. The UI preserves the caller's locale and accepts a
caller-selected POSIX-compatible `CONFIG_SHELL`. To use a separately built
ncurses, supply both its matching header and library flags, for example:

```sh
prefix="$(brew --prefix ncurses)"
make HOSTCC=clang HOST_CURSES_CFLAGS="-I$prefix/include -I$prefix/include/ncursesw" \
     HOST_CURSES_LIBS="-L$prefix/lib -lncursesw" menuconfig
```

As an independent experimental reference, the PDCursesMod VT backend can
be built from its source and selected with matching `HOST_CURSES_CFLAGS`
and `HOST_CURSES_LIBS`. Original PDCurses targets graphics/console
backends rather than a Unix terminal; the VT fork provides a terminal
port. Its terminfo functions are stubs, so the menu uses portable ASCII
graphics and does not ask those functions for color restrictions. The
runtime checks the port, cell size and wide-character ABI before opening
the screen. The VT port encodes double Escape as ALT_ESC, so it is
normalized to the same cancellation key as ncurses. The default remains ncurses; no additional package or
download is required for normal builds. The pinned v4.5.4 VT port has
a known disconnected-terminal input/teardown problem; do not use it as a
production replacement until the independent disconnect test passes.

The color palette is chosen from the active terminal description, not
the OS. Menuconfig reuses identical foreground/background pairs and
keeps borders, text and selections readable without depending on bold
being rendered as a brighter color. If the terminal forbids alternate
graphics or bold in color mode, those attributes are omitted. If it has
too few pairs, the menu falls back to monochrome. To explicitly request
the monochrome theme use `MENUCONFIG_COLOR=mono ./build.sh menuconfig`.
The Terminal profile still controls the actual RGB values.

Apple documents profile-specific [text and ANSI color settings](https://support.apple.com/guide/terminal/trmltxt/mac)
and [terminal type, encoding and keyboard settings](https://support.apple.com/guide/terminal/trmladvn/mac),
including the option to display East Asian Ambiguous Unicode characters as
wide. Apple also [builds wide curses without a separate w library suffix](https://github.com/apple-oss-distributions/ncurses/blob/1d2f7b26157890a542d967be0d1236e7a97f8f5b/patches.applied/make.diff).
Thus the library name alone cannot establish the character ABI. Run the
read-only terminal capability comparison from the affected Terminal window:

```sh
./build.sh menuconfig-diagnose
```

It reports build/runtime curses versions, TERM, locale cell widths, actual
dimensions and effective graphics/color/text selection. It also separates
the initialized color limits from the advertised terminfo limits, reports
ACS switching and background-erase capabilities, and compares libc cell
widths against cursor advance in a curses window. Neither measurement
proves the physical Terminal profile draws those cells correctly.
It does not load or save a configuration. If Terminal uses ambiguous-wide glyphs or a font with
unexpected widths, compare the same menu with both ASCII overrides:

```sh
MENUCONFIG_GLYPHS=ascii MENUCONFIG_TEXT=ascii ./build.sh menuconfig
```

The host UI honors `HOSTCC` independently from the x86 firmware compiler.
The CI compiler parity test switches between real GCC and Clang in one
host output directory and compares screen cells at `-O0` and `-O2`
using the same curses provider. A compiler name is not a reason to
change the layout. The diagnostic uses the same locale as menuconfig.

During a live terminal resize, menuconfig pauses if a dialog no longer
fits. Enlarge the window to resume the same menu, dialog, or input without
implicitly exiting or saving. A resize forces a clean repaint.

Terminal fonts are selected by the terminal emulator, not ncurses or the
firmware. Menuconfig checks the terminal's advertised alternate graphics
characters and uses a complete printable ASCII frame if connected line shapes
are missing or share the same mapping. Arrows are validated independently. If boxes or
arrows still appear as incorrect characters (for example with a custom
font or inaccurate terminfo), use a plain ASCII menu without changing
the terminal's global settings:

```sh
MENUCONFIG_GLYPHS=ascii ./build.sh menuconfig
```

Menu text is measured and clipped in terminal cells, not encoded bytes.
A host curses implementation that cannot render multibyte text correctly
uses printable replacements, while the configuration value keeps its
original bytes. Terminal font metrics and complex grapheme shaping remain
the terminal emulator's responsibility.

SeaBIOS stages the background, frame and relative child windows before
one terminal update. Replacing a dialog restores uncovered cells even
if the background itself has not changed. Borders use bounded line
primitives rather than advancing through the lower-right cell, prompts
cannot overwrite their reserved controls, and resizing keeps input,
button focus and help scroll positions. Host compiler and linker
flag, compiler-version, SDK and library changes invalidate stale Kconfig
artifacts independently of firmware objects. Each successful compile or
link records its own command identity, including driver-wide HOSTCFLAGS
during linking. This works even when older GNU Make cannot distinguish
two modification times within the same second. Linux kernel module inventory targets are not SeaBIOS options.

Build for QEMU (along with KVM, Xen, and Bochs)
-----------------------------------------------

To build for QEMU (and similar), one should be able to run "make" in
the main directory. The resulting file "out/bios.bin" contains the
processed bios image.

One can use the resulting binary with QEMU by using QEMU's "-bios"
option. For example:

`qemu -bios out/bios.bin -fda myfdimage.img`

One can also use the resulting binary with Bochs. For example:

`bochs -q 'floppya: 1_44=myfdimage.img' 'romimage: file=out/bios.bin'`

Build for coreboot
------------------

To build for coreboot please see the coreboot build instructions at:
<http://www.coreboot.org/SeaBIOS>

Build as a UEFI Compatibility Support Module (CSM)
--------------------------------------------------

To build as a CSM, first run kconfig (make menuconfig) and enable
CONFIG_CSM. Then build SeaBIOS (make) - the resulting binary will be
in "out/Csm16.bin".

This binary may be used with the OMVF/EDK-II UEFI firmware. It will
provide "legacy" BIOS services for booting non-EFI operating systems
and will also allow OVMF to display on otherwise unsupported video
hardware by using the traditional VGA BIOS. (Windows 2008r2 is known
to use INT 10h BIOS calls even when booted via EFI, and the presence
of a CSM makes this work as expected too.)

Having built SeaBIOS with CONFIG_CSM, one should be able to drop the
result (out/Csm16.bin) into an OVMF build tree at
OvmfPkg/Csm/Csm16/Csm16.bin and then build OVMF with 'build -D
CSM_ENABLE'. The SeaBIOS binary will be included as a discrete file
within the 'Flash Volume' which is created, and there are tools which
will extract it and allow it to be replaced.

Distribution builds
===================

If one is building a binary version of SeaBIOS as part of a package
(such as an rpm) or for wide distribution, please provide the
EXTRAVERSION field during the build. For example:

`make EXTRAVERSION="-${RPM_PACKAGE_RELEASE}"`

The EXTRAVERSION field should provide the package version (if
applicable) and the name of the distribution (if that's not already
obvious from the package version). This string will be appended to the
main SeaBIOS version. The above information helps SeaBIOS developers
correlate defect reports to the source code and build environment.

If one is building a binary in a build environment that does not have
access to the git tool or does not have the full SeaBIOS git repo
available, then please use an official SeaBIOS release tar file as
source. If building from a snapshot (where there is no official
SeaBIOS tar) then one should generate a snapshot tar file on a machine
that does support git using the scripts/tarball.sh tool. For example:

`scripts/tarball.sh`

The tarball.sh script encodes version information in the resulting tar
file which the build can extract and include in the final binary. The
above EXTRAVERSION field should still be set when building from a tar.

Overview of files in the repository
===================================

The **src/** directory contains the main bios source code. The
**src/hw/** directory contains source code specific to hardware
drivers. The **src/fw/** directory contains source code for platform
firmware initialization. The **src/std/** directory contains header
files describing standard bios, firmware, and hardware interfaces.

The **vgasrc/** directory contains code for
[SeaVGABIOS](SeaVGABIOS.md).

The **scripts/** directory contains helper utilities for manipulating
and building the final roms.

The **out/** directory is created by the build process - it contains
all intermediate and final files.

When reading the C code be aware that code that runs in 16bit mode can
not arbitrarily access non-stack memory - see [Memory
Model](Memory_Model.md) for more details. For information on the major
C code functions and where code execution starts see [Execution and
code flow](Execution_and_code_flow.md).


### AMD Radeon HD 6410D (Llano/SUMO2) experimental handoff

`vgasrc/sumo2fb.h` decodes a stable, already initialized display-pipe
snapshot for candidate PCI IDs 1002:9644 and 1002:9645. Its register
layout and pitch/viewport units follow AMD's Radeon Linux code:
[evergreen_reg.h](https://github.com/torvalds/linux/blob/v6.12/drivers/gpu/drm/radeon/evergreen_reg.h)
and [atombios_crtc.c](https://github.com/torvalds/linux/blob/v6.12/drivers/gpu/drm/radeon/atombios_crtc.c).
The supplied platform mapping must identify the confirmed UMA VRAM
base, CPU aperture base, aperture length and installed/reserved VRAM.
Neither the RV100 register set nor the PCI BAR size alone establishes it.
The fixed framebuffer adapter `sumo2fb_install()` hands a validated
RGB565 or XRGB8888 surface to the existing coreboot-style VBE renderer.
It refuses tiled, byte-swapped, panned, blanked, pending-update, unsupported
format and out-of-bounds surfaces. It does not program hardware, run ATOM
commands, or enable a new default VGA ROM. There is no live capture
caller yet; the HP and a dedicated QEMU SUMO2 model remain unverified.

The WHP-Drivers Radeon register-survey documentation is a useful starting
point for gathering evidence on the HP. A complete stable scanout snapshot
and independently confirmed CPU/UMA mapping are required before installing
this handoff. Do not flash this experimental code or use it as an RV100 ROM.

Run the host regression:
```sh
cc -std=c11 -Wall -Wextra -Werror tests/sumo2fb-test.c -o /tmp/sumo2fb-test
/tmp/sumo2fb-test
```


### GRUB-loadable SeaBIOS and hybrid EFI media

X86-Firmware owns the canonical `config.grub` Multiboot profile, ELF
payload, framebuffer VGA ROM and hybrid media assembler. No QEMU checkout
is necessary if the appropriate i386 ELF compiler and GRUB EFI tools
are already installed.

The GRUB fork is also available as a source-only Git submodule at
`toolchains/grub`. Initialize it when working on or building GRUB itself:

```sh
git submodule update --init toolchains/grub
```

This checks out the exact firmware-pinned revision, not the moving branch tip.
A normal SeaBIOS ROM or menuconfig build does not require this checkout.
The standalone source bootstrap builds both IA32 and x86-64 EFI from
this exact revision using the fork's toolchain frontend; the default is native WHP LLVM/Clang for utilities and freestanding GNU cross GCC for EFI modules. Use
`./build.sh grub-tools out/grub-tools` for the tool build alone. No QEMU
checkout or Homebrew package installation is performed. The host needs GNU Make, a seed compiler, CMake, Ninja, Git, Python, GMP, MPFR, MPC, and the GRUB bootstrap
prerequisites (Autoconf, Automake, gettext/autopoint, flex, bison, etc.).
GRUB's own bootstrap imports the compatible 2022 Gnulib revision
`9f48fb9` from the WHP gnulib fork, not Savannah. The current WHP
gnulib tip is thousands of commits newer; advancing the import requires
revalidating GRUB's existing Gnulib patches, separately from the provider swap. For the explicit LLVM-target lane on macOS, set
`GRUB_LLVM_BIN` to your WHP LLVM or Homebrew LLVM bin directory if needed;
`GRUB_HOST_CC` chooses the host compiler separately. `GRUB_JOBS` controls
GRUB's parallel build (default 2). The two validated EFI tools are cached
under the source revision and toolchain fingerprint, and the generated
`tools.env` is published only when both formats pass a real mkimage probe.
The standalone `seeds/git.sh --check` reports the selected Git executable.
Use `SEABIOS_GIT_SEED=/absolute/path/to/git` to override discovery; an
existing `GIT` or `WHP_GIT_SEED` is also honored. The seed checks a real
local fetch before selecting a provider, prefers working non-system Git
(including Homebrew on macOS), and passes the same executable to parent,
nested GRUB/SDCC and gnulib bootstrap operations. It never installs Git.

Set `GRUB_SOURCE_AUTO_INIT=0` to require an existing exact gitlink checkout. Otherwise a clean detached older checkout fast-forwards to the committed pin; newer, dirty, attached or divergent checkouts are preserved. QEMU's existing
compiler/bootstrap path retains its matching GRUB pin until that path is
migrated; CI checks that the two source revisions agree.

```sh
./build.sh grub-payload -j2
./build.sh grub-iso tools.env out/grub-payload/bios.bin.elf out/hybrid.iso
```

The first command uses a dedicated `out/grub-payload/` directory; `OUT=`
can choose another one. It does not alter the ordinary .config. The
second command accepts a trusted shell configuration specifying the
installed GRUB tools and module directories, for example:

```sh
GRUB_I386_MKIMAGE=/path/to/i386-efi-grub-mkimage
GRUB_I386_MODULE_DIR=/path/to/grub/i386-efi
GRUB_X86_64_MKIMAGE=/path/to/x86_64-efi-grub-mkimage
GRUB_X86_64_MODULE_DIR=/path/to/grub/x86_64-efi
XORRISO=xorriso
MFORMAT=mformat
MMD=mmd
MCOPY=mcopy
```

The VGA ROM defaults to `vgabios.bin` beside the ELF payload; set
`SEABIOS_VGABIOS` for an explicit file. QEMU's existing managed
`SEABIOS_BUILD_ROOT` and tool selection remain compatible. QEMU owns
its pinned toolchain bootstrap and consumes the firmware builder through
the pinned X86-Firmware submodule; it no longer carries a second ISO
implementation or configuration profile. Both EFI images and the optical
and USB media layout are validated before publishing the ISO. The media
test uses synthetic EFI images and does not prove a real machine boots.


Alternatively, in `./build.sh menuconfig` select **General Features →
Build GRUB boot handoff ISO (IA32 + x86-64 UEFI)**, save, then run
`./build.sh`. This builds only the isolated canonical GRUB payload and ISO
in `OUT/grub-payload/` and `OUT/whp-seabios-hybrid.iso`; the regular
firmware configuration is not changed or built first. Deselect it to
return to the ordinary firmware build. It defaults off and direct
`make all` is unchanged. The launcher builds both GRUB EFI tools from the pinned fork and uses the
generated configuration by default. A leftover root-level `tools.env` is
not selected automatically. Pass `GRUB_ISO_TOOL_CONFIG=tools.env` to
intentionally reuse a trusted configuration.
For intentionally installed GRUB tools, set `GRUB_ISO_PROVIDER=installed`
(or supply a trusted `GRUB_ISO_TOOL_CONFIG`). `GRUB_ISO_OUTPUT` overrides
the ISO destination. No packages are automatically installed. Both EFI
images embed the GOP module and Multiboot loader so firmware graphics can
be handed to the legacy payload; actual boot behavior still requires an
emulator or hardware test.

### Pinned GNU x86 cross-compiler alternative

The lazy `toolchains/gcc` and `toolchains/binutils-gdb` gitlinks use the
same WHP fork revisions as QEMU. Build only freestanding C and its compiler
support library (libgcc), with matching GNU assembler, linker and object
tools. No native GCC rebuild, target libc, C++ standard library or OS
sysroot is needed. A host C/C++ compiler, GNU Make, Python, GMP, MPFR,
MPC, flex, bison and the source build prerequisites must already exist.
On macOS the optional Homebrew math-library prefixes are detected;
`CROSS_GCC_GMP`, `CROSS_GCC_MPFR`, `CROSS_GCC_MPC` override them.
`CROSS_GCC_HOST_CC`, `CROSS_GCC_HOST_CXX` and the corresponding
`CROSS_GCC_HOST_CFLAGS/CXXFLAGS/CPPFLAGS/LDFLAGS` are host-only;
`CROSS_GCC_JOBS` bounds the build. For example:

```sh
cross=$(./build.sh cross-gcc out/cross-gcc i686-elf)
./build.sh grub-payload CROSS_PREFIX="$cross"
GRUB_TARGET_TOOLCHAIN=gnu ./build.sh grub-tools out/grub-tools
./build.sh grub-iso out/grub-tools/tools.env out/grub-payload/bios.bin.elf out/hybrid.iso
```

The GNU GRUB route builds separate i686-elf and x86_64-elf toolchains
and retains the native host compiler for GRUB utilities. The GNU route is now the default for source GRUB builds. Explicit
`GRUB_TARGET_TOOLCHAIN=llvm` retains the previous LLVM-target comparison lane and neither fetches nor builds GCC. Each GNU
source build validates the machine/class and type of actual ELF relocatable
and executable links before publishing its prefix. No silent compiler
fallback occurs. `CROSS_GCC_SOURCE_AUTO_INIT=0` requires initialized
exact checkouts. A mismatched or locally modified checkout is rejected.
Ignored in-source artifacts (such as `config.status`) are isolated by
building that dependency from an exact Git archive on a cache miss;
clean dependencies continue to build directly from their checkout.
No ignored or user-owned files are deleted from the dependency.

### Native LLVM host and GNU firmware handoff (default)

The hybrid ISO source build prepares the pinned WHP GNU Bash before
building the pinned native WHP LLVM Clang, then
uses that C/C++ compiler for building the host-side GNU cross tools and
the GRUB utilities. The pinned GCC and Binutils produce both i686-elf
and x86_64-elf EFI intermediates; the i686 prefix is also passed to the
SeaBIOS payload build, independently of the native HOSTCC selection.
This happens before any PATH-based x86 compiler discovery, so an ARM64e
host does not need an installed x86 cross compiler to enter the build.
Normal ROM and menuconfig builds remain lazy and do not build LLVM or Bash.
Use `./build.sh host-bash out/host-bash` to build only the pinned shell.
The bootstrap uses an independently capability-checked Bash seed, disables
NLS and interactive editing dependencies, and builds only the shell executable.
The validated native shell becomes the source-build interpreter and is
reused by LLVM, GCC, GRUB and the hybrid payload; `SEABIOS_BUILD_BASH` can
name an explicitly selected existing executable. No system shell is replaced.
The native linker seed is selected before LLVM configuration. It must
actually link and run C and C++ through the compiler driver, including
the selected macOS architecture and SDK. A stable local adapter routes the seed compiler to the same provider;
the firmware-only Clang records that provider's exact path as its default.
Set `SEABIOS_LD_SEED=/path/to/ld` to require an explicit native linker,
or inspect the selection with `./seeds/ld.sh --check`. This never changes
the x86 ELF `LD` or the GNU cross-compiler prefix.

The native host bootstrap builds only Clang (with its `clang++` driver
alias), resource headers, and required compiler build-time dependencies.
It does not build the LLVM archive tools, linker, analysis utilities,
extra drivers, runtimes, or a full native LLVM installation. The GNU target
provider supplies the x86 archive, assembler, and linker tools. The host
profile is part of the cache key.

```sh
GRUB_HOST_ARCH=arm64e ./build.sh  # with hybrid ISO selected on Apple Silicon
./build.sh host-llvm out/host-llvm
```

Set `GRUB_HOST_LLVM_BIN` to the bin directory of an existing WHP LLVM
host build (e.g. QEMU's native LLVM install) to reuse it rather than
rebuild it. Explicit `GRUB_HOST_CC`/`GRUB_HOST_CXX` allow a seed/control
compiler. `GRUB_TARGET_TOOLCHAIN=llvm` retains the explicit former
target lane. `HOST_LLVM_SEED_CC`/`HOST_LLVM_SEED_CXX` name the initial
native seed, and `HOST_LLVM_JOBS` bounds source compilation. The host
build validates native C and C++ execution and, on macOS, the exact
Mach-O subtype/architecture of both the compiler and its default
outputs. No ARM64e-to-ARM64 fallback is performed.

### Dedicated USB boot disk image

In `./build.sh menuconfig`, enable **Build GRUB boot handoff USB disk
(IA32 + x86-64 UEFI)**, then run `./build.sh`. The default artifact is
`out/whp-seabios-usb.img` (override with `GRUB_USB_OUTPUT`). You can
enable the hybrid ISO at the same time; both use one dedicated payload
build and the same two GRUB EFI executables. The USB-only path needs
mtools and Python but does not require xorriso.

To package an existing payload and matching VGA ROM:

    ./build.sh grub-usb tools.env out/grub-payload/bios.bin.elf out/usb.img
    ./build.sh grub-media tools.env out/grub-payload/bios.bin.elf out/hybrid.iso out/usb.img

The raw image has a protective MBR, primary and backup GPT headers and
entry arrays, and a 64 MiB FAT32 EFI System Partition at 1 MiB. It
contains both `EFI/BOOT/BOOTIA32.EFI` and `EFI/BOOT/BOOTX64.EFI`, the
matching SeaBIOS ELF/VGA ROM, configuration and content marker. The
partition and GPT checksums are verified before publishing. This is a
512-byte-sector x86 UEFI disk image, not a legacy BIOS/MBR bootloader,
an Apple Silicon boot disk, or a Secure Boot-signed application.
Image generation writes regular files only; physical delivery is a separate,
explicitly confirmed step.
Test the image as a removable disk in an x86 UEFI VM before writing it to
physical media. Physical boot and compatibility remain hardware-dependent.

References: UEFI GPT disk layout and removable boot selection:
https://uefi.org/specs/UEFI/2.11/05_GUID_Partition_Table_Format.html
https://uefi.org/specs/UEFI/2.10_A/03_Boot_Manager.html


### File or physical media destination

The new menu setting **Ask whether to write physical USB/optical media
after building** enables a destination question for each selected image.
File is the default, and unattended builds always retain files only.
The original verified ISO/USB image remains available even after physical
delivery. To deliver an existing image:

    ./build.sh grub-write-usb out/whp-seabios-usb.img
    ./build.sh grub-burn-iso out/whp-seabios-hybrid.iso

Both require an interactive terminal and an exact target confirmation.
USB delivery lists eligible whole external USB disks (macOS or Linux);
it rejects internal devices, partitions, unknown/non-512-byte sector
geometry and other unsafe destinations. Linux volumes must be unmounted
first. macOS requests a normal unmount only after confirmation. The GPT
backup is relocated to the disk's actual final sector, and the written
ranges are read back and checked. The remaining disk area is not securely
erased. The operation destroys the old partition map and may destroy
existing data. No automatic privilege escalation is attempted.

Optical delivery lists actual optical drives and accepts a selected
burner: macOS uses the native hdiutil device list and verified burn,
Linux uses xorriso with blank-media admission and byte readback. CD-R,
DVD and BD support depends on the drive and inserted blank media; no
erase/format option is issued. The caller must provide suitable media.
No physical media is automatically selected or used during CI.
