#!/bin/sh
# SPDX-License-Identifier: LGPL-3.0-or-later
# Build the pinned host compiler for MCS-51 firmware only.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
src="$root/toolchains/sdcc"
git=$("$root/seeds/git.sh" --print-seed) || exit "$?"
export GIT="$git" SEABIOS_GIT_SEED="$git"
make=${MAKE:-make}
jobs=${SDCC_JOBS:-2}
case "$jobs" in ''|*[!0-9]*|0) echo 'SDCC_JOBS must be positive' >&2; exit 2;; esac
[ "$#" -eq 1 ] || { echo "usage: $0 INSTALL_PREFIX" >&2; exit 2; }
mkdir -p "$1"
prefix=$(CDPATH= cd -- "$1" && pwd -P)
case "$prefix/" in "$root/"*) echo 'SDCC prefix must be outside firmware source' >&2; exit 2;; esac
# Initialize only the actual recorded source dependency. Do not update an
# already initialized checkout (its revision or edits may be intentional).
case "${SDCC_SOURCE_AUTO_INIT:-1}" in
    0|1) ;;
    *) echo 'SDCC_SOURCE_AUTO_INIT must be 0 or 1' >&2; exit 2 ;;
esac
[ "$("$git" -C "$root" ls-tree HEAD toolchains/sdcc | cut -d ' ' -f 1)" = 160000 ] ||
    { echo 'SDCC source gitlink is missing' >&2; exit 1; }
pin=$("$git" -C "$root" rev-parse --verify HEAD:toolchains/sdcc)
if [ ! -e "$src/.git" ]; then
    [ "${SDCC_SOURCE_AUTO_INIT:-1}" = 1 ] ||
        { echo 'Initialize the pinned dependency: git submodule update --init toolchains/sdcc' >&2; exit 1; }
    "$git" -C "$root" submodule update --init --checkout -- toolchains/sdcc >&2
fi
actual=$("$git" -C "$src" rev-parse --show-toplevel 2>/dev/null || :)
[ "$actual" = "$src" ] && [ "$("$git" -C "$src" rev-parse HEAD)" = "$pin" ] ||
    { echo 'SDCC checkout differs from the recorded pin; resolve it before building' >&2; exit 1; }
[ -z "$("$git" -C "$src" status --porcelain)" ] ||
    { echo 'SDCC checkout has local changes; use an explicit external compiler for experiments' >&2; exit 1; }

# Host-side build only: never pass the x86 or MCU target flags to configure.
unset CC CXX CPP AS LD AR NM STRIP RANLIB OBJCOPY OBJDUMP
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS MAKEFLAGS MFLAGS MAKEOVERRIDES MAKELEVEL
unset SDCC_HOME SDCC_INCLUDE SDCC_LIB
export CC="${SDCC_HOSTCC:-cc}" CXX="${SDCC_HOSTCXX:-c++}"
export LC_ALL=C
work=$(mktemp -d "${TMPDIR:-/tmp}/whp-sdcc.XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM
identity=$(printf '%s\n' "$pin" "$(uname -s)" "$(uname -m)" "$CC" "$CXX" "$("$CC" --version)" "$("$CXX" --version)" | cksum)
probe()
{
    [ -x "$prefix/bin/sdcc" ] && [ -x "$prefix/bin/makebin" ] || return 1
    printf '%s\n' 'void main(void) { for (;;) {} }' > "$work/probe.c"
    (cd "$work" && PATH="$prefix/bin:$PATH" "$prefix/bin/sdcc" -mmcs51 --model-small probe.c &&
        "$prefix/bin/makebin" -s 8192 < probe.ihx > probe.bin &&
        [ "$(wc -c < probe.bin)" -eq 8192 ])
}
if [ -f "$prefix/.whp-sdcc-pin" ] && [ "$(cat "$prefix/.whp-sdcc-pin")" = "$identity" ] && probe >&2; then
    printf '%s\n' "$prefix/bin"
    exit 0
fi
# A prefix belongs to one successful build; do not overwrite unrelated tools.
if [ -e "$prefix/bin" ] || [ -e "$prefix/.whp-sdcc-pin" ]; then
    echo 'SDCC prefix is stale or occupied; select a fresh install prefix' >&2
    exit 1
fi
mkdir "$work/source"
"$git" -C "$src" archive "$pin" > "$work/source.tar"
tar -xf "$work/source.tar" -C "$work/source"
# Keep runtime libraries, assembler, linker, preprocessor and makebin enabled.
(
    cd "$work/source"
    sh ./configure --prefix="$prefix" --disable-ucsim --disable-sdcdb \
        --disable-non-free --disable-z80-port --disable-z180-port \
        --disable-r2k-port --disable-r2ka-port --disable-r3ka-port \
        --disable-r4k-port --disable-r5k-port --disable-r6k-port \
        --disable-sm83-port --disable-tlcs90-port --disable-ez80-port \
        --disable-z80n-port --disable-r800-port --disable-ds390-port \
        --disable-ds400-port --disable-pic14-port --disable-pic16-port \
        --disable-hc08-port --disable-s08-port --disable-stm8-port \
        --disable-pdk13-port --disable-pdk14-port --disable-pdk15-port \
        --disable-mos6502-port --disable-mos65c02-port --disable-huc6280-port \
        --disable-f8-port --disable-f8l-port
    "$make" -j "$jobs"
    "$make" -j 1 install
) >&2
probe >&2
printf '%s\n' "$identity" > "$prefix/.whp-sdcc-pin"
printf '%s\n' "$prefix/bin"
