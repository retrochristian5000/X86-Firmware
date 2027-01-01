#!/usr/bin/env bash
# Build source-pinned GRUB EFI tools for the standalone SeaBIOS ISO.
set -euo pipefail
die() { printf 'GRUB EFI: %s\n' "$*" >&2; exit 1; }
[[ $# == 1 ]] || die "usage: $0 OUTPUT_DIRECTORY"
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
mkdir -p -- "$1"
out="$(cd -- "$1" && pwd -P)"
path=toolchains/grub
src="$root/$path"
make_cmd="${MAKE:-make}"
jobs="${GRUB_JOBS:-2}"
case "$jobs" in ''|0|*[!0-9]*) die "GRUB_JOBS must be a positive integer";; esac
case "${GRUB_SOURCE_AUTO_INIT:-1}" in 0|1) ;; *) die "GRUB_SOURCE_AUTO_INIT must be 0 or 1";; esac
SEABIOS_GIT_SEED="$("$root/seeds/git.sh" --print-seed)" || die "Git seed selection failed"
export SEABIOS_GIT_SEED
export GIT="$SEABIOS_GIT_SEED"
[[ -e "$root/.git" ]] || die "source builds require a Git checkout; use installed tools for release archives"
[[ "$("$SEABIOS_GIT_SEED" -C "$root" ls-tree HEAD "$path" | cut -d ' ' -f 1)" == 160000 ]] ||
    die "missing GRUB source gitlink"
revision="$("$SEABIOS_GIT_SEED" -C "$root" rev-parse --verify "HEAD:$path")"
[[ ! -L "$src" ]] || die "refusing symlinked GRUB source checkout"
[[ "$("$SEABIOS_GIT_SEED" -C "$root" ls-files --stage -- "$path")" == "160000 $revision 0"$'\t'"$path" ]] ||
    die "staged GRUB gitlink differs from HEAD; commit it first"
if [[ ! -e "$src/.git" ]]; then
    [[ "${GRUB_SOURCE_AUTO_INIT:-1}" == 1 ]] ||
        die "initialize $path before an offline build"
    "$SEABIOS_GIT_SEED" -C "$root" submodule update --init --checkout -- "$path"
fi
top="$("$SEABIOS_GIT_SEED" -C "$src" rev-parse --show-toplevel)"
[[ "$(cd "$top" && pwd -P)" == "$(cd "$src" && pwd -P)" ]] ||
    die "GRUB source is not its own checkout"
current="$("$SEABIOS_GIT_SEED" -C "$src" rev-parse HEAD)"
if [[ "$current" != "$revision" ]]; then
    [[ "${GRUB_SOURCE_AUTO_INIT:-1}" == 1 ]] ||
        die "GRUB checkout differs from the pinned revision; resolve it before building"
    [[ -z "$("$SEABIOS_GIT_SEED" -C "$src" status --porcelain --untracked-files=all)" ]] ||
        die "GRUB has local changes; refusing to move its checkout"
    if "$SEABIOS_GIT_SEED" -C "$src" symbolic-ref -q HEAD >/dev/null; then
        die "GRUB is on a development branch; refusing to move its checkout"
    fi
    if ! "$SEABIOS_GIT_SEED" -C "$src" cat-file -e "$revision^{commit}" 2>/dev/null; then
        "$SEABIOS_GIT_SEED" -C "$src" fetch --no-tags --no-recurse-submodules origin "$revision"
    fi
    if ! "$SEABIOS_GIT_SEED" -C "$src" merge-base --is-ancestor "$current" "$revision" &&
       [[ "$("$SEABIOS_GIT_SEED" -C "$src" rev-parse --is-shallow-repository)" == true ]]; then
        # Recover enough ancestry to distinguish an older checkout from
        # a divergent or newer local one. Never guess from a shallow clone.
        for deepen in 64 256 1024; do
            "$SEABIOS_GIT_SEED" -C "$src" fetch --deepen="$deepen" --no-tags --no-recurse-submodules origin "$revision"
            "$SEABIOS_GIT_SEED" -C "$src" merge-base --is-ancestor "$current" "$revision" && break
        done
    fi
    "$SEABIOS_GIT_SEED" -C "$src" merge-base --is-ancestor "$current" "$revision" ||
        die "GRUB checkout differs from the pinned revision (not a fast-forward); preserving it"
    [[ "$("$SEABIOS_GIT_SEED" -C "$root" rev-parse --verify "HEAD:$path")" == "$revision" &&
       "$("$SEABIOS_GIT_SEED" -C "$root" ls-files --stage -- "$path")" == "160000 $revision 0"$'\t'"$path" &&
       "$("$SEABIOS_GIT_SEED" -C "$src" rev-parse HEAD)" == "$current" &&
       -z "$("$SEABIOS_GIT_SEED" -C "$src" status --porcelain --untracked-files=all)" ]] ||
        die "GRUB checkout or pin changed during refresh"
    "$SEABIOS_GIT_SEED" -C "$src" checkout --detach "$revision"
fi
[[ "$("$SEABIOS_GIT_SEED" -C "$src" rev-parse HEAD)" == "$revision" ]] ||
    die "GRUB checkout differs from the pinned revision; resolve it before building"
# Git archive deliberately ignores uncommitted files, but refusing dirty
# tracked sources makes that policy clear rather than silently losing edits.
[[ -z "$("$SEABIOS_GIT_SEED" -C "$src" status --porcelain --untracked-files=no)" ]] ||
    die "GRUB has tracked local edits; commit and update the pin first"

command -v "$make_cmd" >/dev/null || die "GNU Make not found: $make_cmd"
make_cmd="$(command -v "$make_cmd")"
make_cmd="$(cd -- "$(dirname -- "$make_cmd")" && pwd -P)/$(basename -- "$make_cmd")"
[[ "$("$make_cmd" --version)" == "GNU Make "* ]] || die "GNU Make is required"
host_cc="${GRUB_HOST_CC:-cc}"
command -v "$host_cc" >/dev/null || die "host compiler not found: $host_cc"
host_cc="$(command -v "$host_cc")"
host_cc="$(cd -- "$(dirname -- "$host_cc")" && pwd -P)/$(basename -- "$host_cc")"
# The pinned fork owns the TARGET_* policy. Keep its LLVM toolchain
# separate from host CFLAGS/SDK flags and from SeaBIOS's ELF cross tools.
provider="${GRUB_TARGET_TOOLCHAIN:-llvm}"
case "$provider" in llvm|gnu) ;; *) die "GRUB_TARGET_TOOLCHAIN must be llvm or gnu";; esac
tool_names=()
if [[ "$provider" == gnu ]]; then
    gcc32="$(MAKE="$make_cmd" bash "$root/scripts/build-cross-gcc.bash" "$out/cross-gcc" i686-elf)"
    gcc64="$(MAKE="$make_cmd" bash "$root/scripts/build-cross-gcc.bash" "$out/cross-gcc" x86_64-elf)"
    PATH="$(dirname "$gcc32"):$(dirname "$gcc64"):$PATH"
    for prefix in "$gcc32" "$gcc64"; do
        for tool in gcc ld objcopy strip nm ranlib; do
            tool_names+=("$prefix$tool")
        done
    done
else
    tool_names=(clang ld.lld llvm-objcopy llvm-strip llvm-nm llvm-ranlib)
    if [[ -n "${GRUB_LLVM_BIN:-}" ]]; then
        [[ -d "$GRUB_LLVM_BIN" ]] || die "GRUB_LLVM_BIN is not a directory"
        GRUB_LLVM_BIN="$(cd -- "$GRUB_LLVM_BIN" && pwd -P)"
        for tool in "${tool_names[@]}"; do
            [[ -x "$GRUB_LLVM_BIN/$tool" ]] || die "missing $GRUB_LLVM_BIN/$tool in selected LLVM"
        done
        PATH="$GRUB_LLVM_BIN:$PATH"
    elif [[ "$(uname -s)" == Darwin ]] && command -v brew >/dev/null &&
         ! command -v llvm-objcopy >/dev/null; then
        prefix="$(brew --prefix llvm 2>/dev/null || true)"
        [[ -z "$prefix" || ! -d "$prefix/bin" ]] || PATH="$prefix/bin:$PATH"
    fi
fi
export PATH
for tool in "${tool_names[@]}" python3; do
    command -v "$tool" >/dev/null || die "missing $tool for $provider target toolchain"
done
# Resolve and fingerprint the real programs, not an old PATH-only cache.
identity="$(
    printf 'schema=2\nrevision=%s\nprovider=%s\nSDKROOT=%s\nMACOSX_DEPLOYMENT_TARGET=%s\n' "$revision" "$provider" "${SDKROOT-}" "${MACOSX_DEPLOYMENT_TARGET-}"
    for tool in "$host_cc" "$make_cmd" "${tool_names[@]}"; do
        executable="$(command -v "$tool")"
        printf '%s\n' "$executable"
        "$executable" --version || die "cannot identify $executable"
    done
)"
key="$(printf '%s\n' "$identity" | python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())')"
base="$out/$revision-$key"
modules=(part_gpt part_msdos fat iso9660 search search_fs_file normal configfile echo efi_gop multiboot multiboot2 reboot halt)
work="$(mktemp -d "$out/.grub-build.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT
# GRUB and gnulib bootstrap call the literal command "git"; route it to
# the selected executable even if that executable has a different name.
mkdir "$work/git-bin"
cat > "$work/git-bin/git" <<'GIT_WRAPPER'
#!/bin/sh
exec "$SEABIOS_GIT_SEED" "$@"
GIT_WRAPPER
chmod +x "$work/git-bin/git"
export PATH="$work/git-bin:$PATH"
usable() {
    local platform="$1" prefix="$2" tool="$2/bin/$1-grub-mkimage" dir="$2/lib/grub/$1"
    [[ -x "$tool" && -f "$dir/moddep.lst" && -f "$prefix/.whp-grub-source" ]] &&
        [[ "$(cat "$prefix/.whp-grub-source")" == "$identity" ]] &&
        "$tool" --version >/dev/null &&
        "$tool" -O "$platform" -d "$dir" -o "$work/$platform.efi" "${modules[@]}" &&
        python3 - "$work/$platform.efi" "$platform" <<'PY'
import pathlib, struct, sys
d = pathlib.Path(sys.argv[1]).read_bytes()
assert len(d) >= 64 and d[:2] == b'MZ'
p, = struct.unpack_from('<I', d, 60)
assert p <= len(d)-94 and d[p:p+4] == b'PE\0\0'
machine, = struct.unpack_from('<H', d, p+4)
magic, = struct.unpack_from('<H', d, p+24)
subsystem, = struct.unpack_from('<H', d, p+24+68)
assert (machine, magic, subsystem) == (
    (0x14c, 0x10b, 10) if sys.argv[2] == 'i386-efi' else (0x8664, 0x20b, 10))
PY
}
prepare_source() {
    [[ -x "$work/source/configure" ]] && return
    mkdir -p "$work/source"
    "$SEABIOS_GIT_SEED" -C "$src" archive --format=tar "$revision" | tar -xf - -C "$work/source"
    [[ -x "$work/source/bootstrap" && -x "$work/source/build-aux/whp-configure-toolchain" ]] ||
        die "the pinned fork lacks bootstrap or its LLVM configure frontend"
    (
        cd "$work/source"
        unset GRUB_CONTRIB
        SKIP_PO=1 ./bootstrap
    )
    [[ -x "$work/source/configure" ]] || die "GRUB bootstrap did not generate configure"
    : > "$work/source/grub-core/extra_deps.lst"
}
build_platform() {
    local platform="$1" triple="$2" prefix="$base/$1" build="$work/$1" stage="$work/stage-$1"
    if usable "$platform" "$prefix"; then
        printf 'GRUB EFI: using validated %s at %s\n' "$platform" "$prefix"
        return
    fi
    prepare_source
    mkdir -p "$build" "$stage" "$base"
    (
        cd "$build"
        unset TARGET_CC TARGET_CFLAGS TARGET_CPPFLAGS TARGET_CCASFLAGS TARGET_LDFLAGS
        unset TARGET_OBJCOPY TARGET_STRIP TARGET_NM TARGET_RANLIB
        export CC="$host_cc" BUILD_CC="$host_cc" HOST_CC="$host_cc"
        export CFLAGS= CPPFLAGS= LDFLAGS= BUILD_CFLAGS= BUILD_CPPFLAGS= BUILD_LDFLAGS=
        export HOST_CFLAGS= HOST_CPPFLAGS= HOST_LDFLAGS=
        if [[ "$provider" == gnu ]]; then
            local cross
            if [[ "$platform" == i386-efi ]]; then cross=i686-elf-; triple=i686-elf
            else cross=x86_64-elf-; triple=x86_64-elf; fi
            export TARGET_CC="${cross}gcc" TARGET_OBJCOPY="${cross}objcopy" TARGET_STRIP="${cross}strip"
            export TARGET_NM="${cross}nm" TARGET_RANLIB="${cross}ranlib"
        fi
        "$work/source/build-aux/whp-configure-toolchain" \
            --with-target-toolchain="$provider" --target="$triple" --with-platform=efi \
            --disable-nls --disable-grub-mkfont --disable-grub-themes \
            --disable-grub-mount --disable-device-mapper --disable-grub-protect \
            --program-prefix="$platform-" --prefix="$prefix" --libdir="$prefix/lib"
        "$make_cmd" -j"$jobs"
        "$make_cmd" DESTDIR="$stage" install
    )
    local staged="$stage$prefix"
    printf '%s\n' "$identity" > "$staged/.whp-grub-source"
    usable "$platform" "$staged" || die "built $platform failed EFI/module validation"
    # Never remove a working toolchain until its staged replacement passes.
    if [[ -e "$prefix" ]]; then
        mv -- "$prefix" "$work/old-$platform"
    fi
    if ! mv -- "$staged" "$prefix"; then
        [[ ! -e "$work/old-$platform" ]] || mv -- "$work/old-$platform" "$prefix"
        die "could not publish $platform"
    fi
    if ! usable "$platform" "$prefix"; then
        mv -- "$prefix" "$work/failed-$platform"
        [[ ! -e "$work/old-$platform" ]] || mv -- "$work/old-$platform" "$prefix"
        die "installed $platform failed validation"
    fi
}
build_platform i386-efi i386-none-elf
build_platform x86_64-efi x86_64-none-elf
# Do not publish a config until both architectures pass.
{
    printf 'GRUB_I386_MKIMAGE=%q\n' "$base/i386-efi/bin/i386-efi-grub-mkimage"
    printf 'GRUB_I386_MODULE_DIR=%q\n' "$base/i386-efi/lib/grub/i386-efi"
    printf 'GRUB_X86_64_MKIMAGE=%q\n' "$base/x86_64-efi/bin/x86_64-efi-grub-mkimage"
    printf 'GRUB_X86_64_MODULE_DIR=%q\n' "$base/x86_64-efi/lib/grub/x86_64-efi"
    printf 'GRUB_SOURCE_REVISION=%q\n' "$revision"
    printf 'GRUB_TARGET_TOOLCHAIN=%q\n' "$provider"
} > "$work/tools.env"
mv -- "$work/tools.env" "$out/tools.env"
printf 'GRUB EFI: %s\n' "$out/tools.env"
