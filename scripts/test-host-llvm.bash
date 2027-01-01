#!/usr/bin/env bash
# Source-pin and native execution/cache contract without a full LLVM build.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fixture="$tmp/firmware"
mkdir -p "$fixture"/{scripts,seeds,src,toolchains/llvm-project/llvm}
cp "$root/scripts/build-host-llvm.bash" "$fixture/scripts/"
cp "$root/seeds/bash.sh" "$fixture/seeds/"
cp "$root/seeds/git.sh" "$root/seeds/ld.sh" "$root/seeds/ld.py" "$fixture/seeds/"
cp "$root/scripts/host-sdk.bash" "$root/scripts/resolve-host-sdk.py" "$fixture/scripts/"
cp "$root/build.sh" "$fixture/"
chmod +x "$fixture/build.sh"
touch "$fixture/Makefile" "$fixture/src/Kconfig" "$fixture/toolchains/llvm-project/llvm/CMakeLists.txt"
src="$fixture/toolchains/llvm-project"
git -C "$src" init -q
git -C "$src" add .
git -C "$src" -c user.name=Test -c user.email=test@example.invalid commit -qm source
git -C "$fixture" init -q
git -C "$fixture" add scripts seeds build.sh Makefile src
git -C "$fixture" update-index --add --cacheinfo "160000,$(git -C "$src" rev-parse HEAD),toolchains/llvm-project"
git -C "$fixture" -c user.name=Test -c user.email=test@example.invalid commit -qm parent
cat > "$tmp/cmake" <<'MOCK'
#!/bin/bash
set -eu
if [[ "$1" == --version ]]; then echo 'cmake version fixture'; exit; fi
printf '%s\n' "$*" >> "$TEST_LOG"
if [[ "$1" == -S ]]; then
    linker= default=
    for arg do
        case "$arg" in
            -DCMAKE_LINKER=*) linker="${arg#*=}" ;;
            -DCLANG_DEFAULT_LINKER=*) default="${arg#*=}" ;;
        esac
    done
    [[ -x "$linker" && "$default" == "$linker" ]]
fi
if [[ "$1" == --build ]]; then
    # The firmware bootstrap may build compiler dependencies, not extra tools.
    [[ $# == 7 && "$3" == --target && "$4" == clang && "$5" == clang-resource-headers && "$6" == --parallel ]] || {
        printf "unexpected native LLVM build targets: %s\n" "$*" >&2; exit 12;
    }
    bin="$2/bin"
    mkdir -p "$bin"
    for tool in clang clang++; do
        cc=gcc; [[ "$tool" == clang ]] || cc=g++
        printf '#!/bin/sh\nif [ "$1" = --version ]; then echo "clang host fixture"; else exec %s "$@"; fi\n' "$cc" > "$bin/$tool"
        chmod +x "$bin/$tool"
    done
fi
MOCK
cat > "$tmp/ninja" <<'MOCK'
#!/bin/sh
echo 'ninja fixture'
MOCK
chmod +x "$tmp/cmake" "$tmp/ninja"
export SEABIOS_BUILD_BASH="$(command -v bash)"
export TEST_LOG="$tmp/log" HOST_LLVM_CMAKE="$tmp/cmake" HOST_LLVM_NINJA="$tmp/ninja"
export HOST_LLVM_SOURCE_AUTO_INIT=0 SEABIOS_AUTO_PULL=0
unset GRUB_HOST_ARCH
bin="$(cd "$fixture" && ./build.sh host-llvm "$tmp/output")"
test -x "$bin/clang"
test "$bin" = "$(cd "$fixture" && ./build.sh host-llvm "$tmp/output")"
test "$(wc -l < "$TEST_LOG")" = 2
# A broken explicit native linker must fail before CMake is invoked.
if (cd "$fixture" && SEABIOS_LD_SEED=false ./build.sh host-llvm "$tmp/output") >"$tmp/error" 2>&1; then
    echo "broken native linker accepted" >&2; exit 1
fi
grep -Fq "explicit SEABIOS_LD_SEED is unusable" "$tmp/error"
test "$(wc -l < "$TEST_LOG")" = 2
grep -Fxq 'targets=clang clang-resource-headers' "$(dirname "$bin")/.whp-host-llvm"
for option in -DLLVM_ENABLE_PROJECTS=clang -DLLVM_BUILD_TOOLS=OFF \
    -DCLANG_BUILD_TOOLS=OFF -DCLANG_LINKS_TO_CREATE=clang++ \
    -DLLVM_INCLUDE_TOOLS=ON -DLLVM_INCLUDE_UTILS=OFF \
    -DLLVM_INCLUDE_RUNTIMES=OFF -DLLVM_ENABLE_BINDINGS=OFF; do
    grep -Fq -- "$option" "$TEST_LOG"
done
# Exercise the Darwin route without introducing a fake target sysroot.
mkdir -p "$tmp/sdk with spaces/usr/include" "$tmp/sdk with spaces/usr/lib" "$tmp/darwin"
touch "$tmp/sdk with spaces/usr/include/stdio.h" "$tmp/sdk with spaces/usr/lib/libSystem.tbd"
printf '{"CanonicalName":"macosx26.2"}\n' > "$tmp/sdk with spaces/SDKSettings.json"
cat > "$tmp/darwin/uname" <<'MOCK_UNAME'
#!/bin/sh
case "$1" in -s) echo Darwin;; -m) echo arm64;; *) exit 2;; esac
MOCK_UNAME
cat > "$tmp/darwin/lipo" <<'MOCK_LIPO'
#!/bin/sh
echo arm64e
MOCK_LIPO
chmod +x "$tmp/darwin/"*
darwin_bin="$(cd "$fixture" && PATH="$tmp/darwin:$PATH" GRUB_HOST_ARCH=arm64e WHP_HOST_SYSROOT="$tmp/sdk with spaces" ./build.sh host-llvm "$tmp/output")"
test "$darwin_bin" != "$bin"
grep -F -- "-DCMAKE_OSX_SYSROOT=$tmp/sdk with spaces" "$TEST_LOG"
grep -F -- '-DCMAKE_OSX_ARCHITECTURES=arm64e' "$TEST_LOG"
printf '{"CanonicalName":"macosx26.3"}\n' > "$tmp/sdk with spaces/SDKSettings.json"
updated_bin="$(cd "$fixture" && PATH="$tmp/darwin:$PATH" GRUB_HOST_ARCH=arm64e WHP_HOST_SYSROOT="$tmp/sdk with spaces" ./build.sh host-llvm "$tmp/output")"
test "$updated_bin" != "$darwin_bin"
git -C "$src" -c user.name=Test -c user.email=test@example.invalid commit --allow-empty -qm newer
if (cd "$fixture" && ./build.sh host-llvm "$tmp/output") > "$tmp/error" 2>&1; then
    echo 'wrong LLVM source pin accepted' >&2; exit 1
fi
grep -q 'differs from committed pin' "$tmp/error"
echo 'Host LLVM pin, native C/C++ execution, cache and mismatched-pin controls passed'
