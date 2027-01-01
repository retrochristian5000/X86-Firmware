#!/usr/bin/env bash
# Freestanding C cross-compiler only: no native GCC, target OS or C++ runtime.
set -euo pipefail
die() { printf 'Cross GCC: %s\n' "$*" >&2; exit 1; }
[[ $# == 2 ]] || die "usage: $0 OUTPUT_DIRECTORY i686-elf|x86_64-elf"
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
target=$2
case "$target" in i686-elf|x86_64-elf) ;; *) die "unsupported target $target";; esac
jobs=${CROSS_GCC_JOBS:-2}
case "$jobs" in ''|0|*[!0-9]*) die "CROSS_GCC_JOBS must be positive";; esac
case "${CROSS_GCC_SOURCE_AUTO_INIT:-1}" in 0|1) ;; *) die "invalid source auto-init policy";; esac
mkdir -p -- "$1"
out="$(cd -- "$1" && pwd -P)"
git_seed="$("$root/seeds/git.sh" --print-seed)"
# Require clean, exact committed gitlinks. The parent updater handles safe
# fast-forwards; never rewind a source checkout or build a staged revision.
pins=()
for module in gcc binutils-gdb; do
    path="toolchains/$module"
    src="$root/$path"
    [[ ! -L "$src" ]] || die "symlinked $module checkout"
    pin="$("$git_seed" -C "$root" rev-parse --verify "HEAD:$path")"
    [[ "$("$git_seed" -C "$root" ls-files --stage -- "$path")" == "160000 $pin 0"$'\t'"$path" ]] ||
        die "missing or staged $module gitlink"
    if [[ ! -e "$src/.git" ]]; then
        [[ "${CROSS_GCC_SOURCE_AUTO_INIT:-1}" == 1 ]] || die "initialize $path for offline build"
        "$git_seed" -C "$root" submodule update --init --checkout -- "$path" >&2
    fi
    top="$("$git_seed" -C "$src" rev-parse --show-toplevel)"
    [[ "$(cd "$top" && pwd -P)" == "$(cd "$src" && pwd -P)" ]] || die "$module is not its own checkout"
    [[ "$("$git_seed" -C "$src" rev-parse HEAD)" == "$pin" ]] || die "$module differs from committed pin; run ./build.sh update"
    [[ -z "$("$git_seed" -C "$src" status --porcelain --untracked-files=all)" ]] || die "$module has local changes"
    [[ -x "$src/configure" ]] || die "$module configure missing"
    pins+=("$pin")
done
make_cmd="$(command -v "${MAKE:-make}")"
[[ "$("$make_cmd" --version)" == "GNU Make "* ]] || die "GNU Make required"
host_cc="$(command -v "${CROSS_GCC_HOST_CC:-cc}")"
host_cxx="$(command -v "${CROSS_GCC_HOST_CXX:-c++}")"
# The libraries are host prerequisites, never target libraries. Explicit
# prefixes take precedence; discover Homebrew keg-only dependencies if present.
math=()
for lib in gmp mpfr mpc; do
    var="CROSS_GCC_$(printf '%s' "$lib" | tr '[:lower:]' '[:upper:]')"
    prefix="${!var-}"
    if [[ -z "$prefix" && "$(uname -s)" == Darwin ]] && command -v brew >/dev/null; then
        formula="$lib"
        [[ "$lib" != mpc ]] || formula=libmpc
        prefix="$(brew --prefix "$formula" 2>/dev/null || true)"
        [[ -d "$prefix/include" ]] || prefix=
    fi
    [[ -z "$prefix" ]] || math+=("--with-$lib=$prefix")
done
# Avoid leaking target flags from SeaBIOS or a preceding bootstrap into host
# configure. Explicit host flags are available for arm64e builds.
export CC="$host_cc" CXX="$host_cxx"
export CFLAGS="${CROSS_GCC_HOST_CFLAGS:--O2}" CXXFLAGS="${CROSS_GCC_HOST_CXXFLAGS:--O2}"
export CPPFLAGS="${CROSS_GCC_HOST_CPPFLAGS-}" LDFLAGS="${CROSS_GCC_HOST_LDFLAGS-}"
unset AS LD AR NM RANLIB STRIP OBJCOPY OBJDUMP CFLAGS_FOR_TARGET CXXFLAGS_FOR_TARGET LDFLAGS_FOR_TARGET CC_FOR_TARGET CXX_FOR_TARGET
source "$root/scripts/host-sdk.bash"
identity="$(printf '%s\n' schema=5 "$target" "${pins[@]}" "${SEABIOS_BUILD_BASH-}" "${CONFIG_SHELL-}" "$CC" "$CXX" "$CFLAGS" "$CXXFLAGS" "$CPPFLAGS" "$LDFLAGS" "${SDKROOT-}" "$host_sdk_identity" "${MACOSX_DEPLOYMENT_TARGET-}" ${math[@]+"${math[@]}"}; "$CC" --version; "$CXX" --version; "$make_cmd" --version)"
key="$(printf '%s\n' "$identity" | python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())')"
work="$(mktemp -d "$out/.cross-build.XXXXXX")"
prefix=
published=0
cleanup() {
    rm -rf -- "$work"
    if [[ "$published" == 0 && -n "$prefix" && "$prefix" == "$out/$target-$key."* ]]; then
        rm -rf -- "$prefix"
    fi
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
validate_binutils() {
    local p="$1" tool banner
    for tool in as ld ar ranlib nm objcopy objdump strip; do
        [[ -x "$p/bin/$target-$tool" ]] || return 1
    done
    banner="$(LC_ALL=C "$p/bin/$target-ranlib" --version)" || return 1
    [[ "$banner" == "GNU ranlib "* ]]
}
validate() {
    local p="$1" tool
    validate_binutils "$p" || return 1
    for tool in gcc as ld ar ranlib nm objcopy objdump strip; do
        [[ -x "$p/bin/$target-$tool" ]] || return 1
    done
    printf 'int probe(void) { return 42; }\n' > "$work/probe.c"
    "$p/bin/$target-gcc" -ffreestanding -fno-pie -c "$work/probe.c" -o "$work/probe.o" &&
    "$p/bin/$target-ar" cr "$work/probe.a" "$work/probe.o" &&
    "$p/bin/$target-ranlib" "$work/probe.a" &&
    "$p/bin/$target-gcc" -nostdlib -Wl,-r -Wl,-u,probe "$work/probe.a" -o "$work/rel.o" &&
    "$p/bin/$target-nm" "$work/rel.o" | grep -Eq "[[:space:]][Tt][[:space:]]probe$" &&
    "$p/bin/$target-gcc" -nostdlib -Wl,-e,probe -Wl,-Ttext,0x2000 "$work/rel.o" -o "$work/probe.elf" &&
    python3 - "$target" "$work/rel.o" "$work/probe.elf" <<'PY'
import pathlib, struct, sys
cls, machine = (1, 3) if sys.argv[1] == "i686-elf" else (2, 62)
for path, kind in zip(sys.argv[2:], (1, 2)):
    d = pathlib.Path(path).read_bytes()
    assert d[:6] == b"\x7fELF" + bytes((cls, 1))
    assert struct.unpack_from("<HH", d, 16) == (kind, machine)
PY
}
stamp="$out/$target-$key.prefix"
if [[ -f "$stamp" ]]; then
    cached="$(cat "$stamp")"
    if [[ "$cached" == "$out/$target-$key."* && -f "$cached/.whp-cross-gcc" ]] &&
        [[ "$(cat "$cached/.whp-cross-gcc")" == "$identity" ]] && validate "$cached"; then
        printf '%s\n' "$cached/bin/$target-"
        exit 0
    fi
fi
# An out-of-tree GNU configure still inspects its source directory. Build
# from an exact archive when ignored files (e.g. config.status, Makefiles,
# generated headers) are present. Never clean or modify a user's checkout.
# Keep the fast, zero-copy route for an uncontaminated dependency.
source_dirs=()
for i in 0 1; do
    module=gcc
    [[ "$i" == 0 ]] || module=binutils-gdb
    src="$root/toolchains/$module"
    ignored="$("$git_seed" -C "$src" ls-files --others --ignored --exclude-standard --directory)"
    if [[ -n "$ignored" ]]; then
        printf 'Cross GCC: isolating ignored files in %s from pinned source\n' "$module" >&2
        snapshot="$work/source/$module"
        mkdir -p "$snapshot"
        "$git_seed" -C "$src" archive --format=tar "${pins[$i]}" | tar -xf - -C "$snapshot"
        src="$snapshot"
    fi
    source_dirs+=("$src")
done
# Do not expose an incomplete toolchain, or overwrite a previous good one.
prefix="$(mktemp -d "$out/$target-$key.XXXXXX")"
mkdir "$work/binutils" "$work/gcc"
(
    cd "$work/binutils"
    "${source_dirs[1]}/configure" --target="$target" --prefix="$prefix" \
        --disable-nls --disable-werror --disable-gdb --disable-gdbserver --disable-sim --disable-gprofng --disable-gold
    "$make_cmd" -j"$jobs" all-binutils all-gas all-ld
    "$make_cmd" install-binutils install-gas install-ld
) >&2
validate_binutils "$prefix" || die "installed GNU Binutils failed tool/version validation before GCC build"
(
    cd "$work/gcc"
    export PATH="$prefix/bin:$PATH"
    "${source_dirs[0]}/configure" --target="$target" --prefix="$prefix" \
        --enable-languages=c --without-headers --disable-bootstrap --disable-multilib \
        --disable-nls --disable-shared --disable-threads --disable-libssp --disable-libquadmath \
        --disable-libgomp --disable-libatomic --disable-libsanitizer --disable-libstdcxx \
        --with-as="$prefix/bin/$target-as" --with-ld="$prefix/bin/$target-ld" \
        ${math[@]+"${math[@]}"}
    "$make_cmd" -j"$jobs" all-gcc all-target-libgcc
    "$make_cmd" install-gcc install-target-libgcc
) >&2
validate "$prefix" || die "built compiler did not produce correct x86 ELF links"
printf '%s\n' "$identity" > "$prefix/.whp-cross-gcc"
printf '%s\n' "$prefix" > "$work/prefix"
mv -- "$work/prefix" "$stamp"
published=1
printf '%s\n' "$prefix/bin/$target-"
