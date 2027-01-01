#!/usr/bin/env bash
# Native host Clang only; target firmware uses the distinct GNU toolchain.
set -euo pipefail
die() { printf 'Host LLVM: %s\n' "$*" >&2; exit 1; }
[[ $# == 1 ]] || die "usage: $0 OUTPUT_DIRECTORY"
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
mkdir -p -- "$1"
out="$(cd -- "$1" && pwd -P)"
jobs=${HOST_LLVM_JOBS:-2}
case "$jobs" in ''|0|*[!0-9]*) die "HOST_LLVM_JOBS must be positive";; esac
case "${HOST_LLVM_SOURCE_AUTO_INIT:-1}" in 0|1) ;; *) die "invalid source auto-init policy";; esac
git_seed="$("$root/seeds/git.sh" --print-seed)"
path=toolchains/llvm-project
src="$root/$path"
[[ ! -L "$src" ]] || die "symlinked LLVM checkout"
pin="$("$git_seed" -C "$root" rev-parse --verify "HEAD:$path")"
[[ "$("$git_seed" -C "$root" ls-files --stage -- "$path")" == "160000 $pin 0"$'\t'"$path" ]] ||
    die "missing or staged LLVM gitlink"
if [[ ! -e "$src/.git" ]]; then
    [[ "${HOST_LLVM_SOURCE_AUTO_INIT:-1}" == 1 ]] || die "initialize $path for offline build"
    "$git_seed" -C "$root" submodule update --init --checkout -- "$path" >&2
fi
top="$("$git_seed" -C "$src" rev-parse --show-toplevel)"
[[ "$(cd "$top" && pwd -P)" == "$(cd "$src" && pwd -P)" ]] || die "LLVM is not its own checkout"
[[ "$("$git_seed" -C "$src" rev-parse HEAD)" == "$pin" ]] || die "LLVM differs from committed pin; run ./build.sh update"
[[ -z "$("$git_seed" -C "$src" status --porcelain --untracked-files=all)" ]] || die "LLVM has local changes"
[[ -f "$src/llvm/CMakeLists.txt" ]] || die "LLVM source is incomplete"
cmake_cmd="$(command -v "${HOST_LLVM_CMAKE:-cmake}")"
ninja_cmd="$(command -v "${HOST_LLVM_NINJA:-ninja}")"
seed_cc="$(command -v "${HOST_LLVM_SEED_CC:-cc}")"
seed_cxx="$(command -v "${HOST_LLVM_SEED_CXX:-c++}")"
host_os="$(uname -s)"
host_arch="$(uname -m)"
arch_args=()
case "$host_arch" in
    arm64|arm64e|aarch64) target=AArch64 ;;
    x86_64|amd64|i?86) target=X86 ;;
    *) die "unsupported native LLVM host $host_arch";;
esac
if [[ "$host_os" == Darwin ]]; then
    requested="${GRUB_HOST_ARCH:-$host_arch}"
    # A native arm64e seed may report arm64 through uname.
    if [[ -z "${GRUB_HOST_ARCH:-}" && "$("$seed_cc" -dumpmachine)" == arm64e-* ]]; then
        requested=arm64e
    fi
    case "$host_arch:$requested" in
        arm64:arm64|arm64:arm64e|arm64e:arm64e|arm64e:arm64|x86_64:x86_64) ;;
        *) die "requested host ABI $requested is not native to $host_arch";;
    esac
    arch_args+=("-DCMAKE_OSX_ARCHITECTURES=$requested")
else
    [[ -z "${GRUB_HOST_ARCH:-}" || "${GRUB_HOST_ARCH}" == "$host_arch" ]] || die "requested host arch is not native"
    requested="$host_arch"
fi
source "$root/scripts/host-sdk.bash"
if [[ "$host_os" == Darwin ]]; then
    arch_args+=("-DCMAKE_OSX_SYSROOT=$SDKROOT")
fi
# Resolve a native linker before configuring LLVM. The seed proves that
# the compiler driver really invokes it and can execute native C/C++.
native_ld="$("$root/seeds/ld.sh" --cc "$seed_cc" --cxx "$seed_cxx" \
    --arch "$requested" --prepare "$out/native-linker")" || die "native linker seed failed"
native_ld_provider="$(cat "$(dirname "$native_ld")/provider.path")" || die "native linker identity is missing"
[[ -x "$native_ld_provider" ]] || die "native linker provider is unavailable"
native_ld_flag="$(python3 -c 'import os,shlex,sys; print(shlex.quote("-B" + os.path.dirname(sys.argv[1]) + "/"))' "$native_ld")"
# Only the host driver and its compiler-generated/resource headers are
# requested. LLVM_INCLUDE_TOOLS must remain ON: LLVM loads the Clang
# project from its tools directory, while LLVM_BUILD_TOOLS controls the
# default tool build. TableGen and other real compiler dependencies
# remain reachable through the explicit clang target.
native_targets=(clang clang-resource-headers)
native_profile=(
    "-DLLVM_TARGETS_TO_BUILD=$target"
    -DLLVM_ENABLE_PROJECTS=clang
    -DLLVM_INCLUDE_TOOLS=ON -DLLVM_BUILD_TOOLS=OFF
    -DLLVM_TOOL_LLVM_DRIVER_BUILD=OFF
    -DLLVM_INCLUDE_UTILS=OFF -DLLVM_BUILD_UTILS=OFF
    -DLLVM_INCLUDE_RUNTIMES=OFF -DLLVM_ENABLE_RUNTIMES=
    -DLLVM_ENABLE_BINDINGS=OFF
    -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF
    -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_DOCS=OFF
    -DLLVM_ENABLE_ZLIB=OFF -DLLVM_ENABLE_ZSTD=OFF -DLLVM_ENABLE_LIBXML2=OFF
    -DLLVM_ENABLE_LIBEDIT=OFF -DLLVM_ENABLE_LIBPFM=OFF
    "-DCMAKE_LINKER=$native_ld_provider"
    "-DCMAKE_EXE_LINKER_FLAGS=$native_ld_flag"
    "-DCMAKE_SHARED_LINKER_FLAGS=$native_ld_flag"
    "-DCMAKE_MODULE_LINKER_FLAGS=$native_ld_flag"
    "-DCLANG_DEFAULT_LINKER=$native_ld_provider"
    -DCLANG_BUILD_TOOLS=OFF -DCLANG_LINKS_TO_CREATE=clang++
    -DCLANG_ENABLE_STATIC_ANALYZER=OFF
)
identity="$(printf '%s\n' schema=5 "$pin" "$host_os" "$requested" "$target" "$cmake_cmd" "$ninja_cmd" "$seed_cc" "$seed_cxx" "${SDKROOT-}" "$host_sdk_identity" "${MACOSX_DEPLOYMENT_TARGET-}" \
    "${SEABIOS_BUILD_BASH-}" "${CONFIG_SHELL-}" "${native_profile[@]}" "targets=${native_targets[*]}"; "$seed_cc" --version; "$seed_cxx" --version; "$cmake_cmd" --version; "$ninja_cmd" --version)"
key="$(printf '%s\n' "$identity" | python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())')"
build="$out/$pin-$key"
bin="$build/bin"
probe="$(mktemp -d "$out/.host-probe.XXXXXX")"
trap 'rm -rf -- "$probe"' EXIT
validate() {
    [[ -x "$bin/clang" && -x "$bin/clang++" ]] || return 1
    "$bin/clang" --version | grep -qi clang || return 1
    printf '#include <stdio.h>\nint main(void) { return puts("host SDK probe") < 0; }\n' > "$probe/host.c"
    printf '#include <vector>\nint main() { std::vector<int> v{1}; return v[0]-1; }\n' > "$probe/host.cc"
    if [[ "$host_os" == Darwin ]]; then
        [[ "$(lipo -archs "$bin/clang")" == "$requested" ]] || return 1
    fi
    "$bin/clang" "$probe/host.c" -o "$probe/c" &&
    "$bin/clang++" "$probe/host.cc" -o "$probe/cxx" &&
    "$probe/c" >&2 && "$probe/cxx" || return 1
    if [[ "$host_os" == Darwin ]]; then
        [[ "$(lipo -archs "$probe/c")" == "$requested" && "$(lipo -archs "$probe/cxx")" == "$requested" ]] || return 1
    fi
}
if [[ -f "$build/.whp-host-llvm" && "$(cat "$build/.whp-host-llvm")" == "$identity" ]] && validate; then
    printf '%s\n' "$bin"
    exit 0
fi
# Seed builds only native tools, never the x86 firmware compiler or target runtimes.
(
    unset CC CXX CFLAGS CXXFLAGS CPPFLAGS LDFLAGS AS LD AR NM RANLIB
    "$cmake_cmd" -S "$src/llvm" -B "$build" -G Ninja \
        "-DCMAKE_MAKE_PROGRAM=$ninja_cmd" "-DCMAKE_C_COMPILER=$seed_cc" "-DCMAKE_CXX_COMPILER=$seed_cxx" \
        -DCMAKE_BUILD_TYPE=Release "${native_profile[@]}" \
        ${arch_args[@]+"${arch_args[@]}"}
    "$cmake_cmd" --build "$build" --target "${native_targets[@]}" --parallel "$jobs"
) >&2
validate || die "source-built native Clang failed host C/C++ execution or ABI validation"
printf '%s\n' "$identity" > "$build/.whp-host-llvm"
printf '%s\n' "$bin"
