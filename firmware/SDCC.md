# SDCC controller firmware toolchain

The `toolchains/sdcc` gitlink pins the separate SDCC fork on its existing
trunk branch. It is a build dependency, not part of the x86 BIOS image.
The native firmware compiler remains GCC. SDCC currently serves CT1741
(MCS-51/8052-compatible firmware); it does not imply support for unrelated
controller architectures such as Intel MCS-48/UPI-41.

Build the pinned dependency only when needed:

```sh
sdcc_bin=$(scripts/bootstrap-sdcc.sh /absolute/path/to/sdcc-prefix)
make -C firmware/ct1741 check all SDCC="$sdcc_bin/sdcc" MAKEBIN="$sdcc_bin/makebin"
```

The bootstrap initializes the missing SDCC gitlink automatically at its exact
recorded revision. It never advances an existing checkout or overwrites edits.
Set SDCC_SOURCE_AUTO_INIT=0 to require a pre-initialized checkout.
GNU Make, a host C/C++
compiler, flex, bison, Boost headers and zlib development headers must
already be installed. SDCC_JOBS defaults to 2. The bootstrap builds
only the MCS-51 port, keeps the matching runtime libraries and toolchain
utilities, and verifies compilation, linking and an 8192-byte binary.
Host compiler overrides are SDCC_HOSTCC and SDCC_HOSTCXX. Use a dedicated
install prefix outside the source checkout; select a fresh prefix if its
pin or host compiler changes. System SDCC remains supported.

For QEMU source builds, prepend the resulting bin directory to PATH
before configuring QEMU. The ordinary x86 BIOS does not require SDCC.
