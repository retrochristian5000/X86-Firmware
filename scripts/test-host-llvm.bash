#!/usr/bin/env bash
# Source-pin and native execution/cache contract without a full LLVM build.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fixture="$tmp/firmware"
mkdir -p "$fixture"/{scripts,seeds,src,toolchains/llvm-project/llvm}
cp "$root/scripts/build-host-llvm.bash" "$fixture/scripts/"
cp "$root/seeds/git.sh" "$fixture/seeds/"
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
if [[ "$1" == --build ]]; then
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
export TEST_LOG="$tmp/log" HOST_LLVM_CMAKE="$tmp/cmake" HOST_LLVM_NINJA="$tmp/ninja"
export HOST_LLVM_SOURCE_AUTO_INIT=0 SEABIOS_AUTO_PULL=0
unset GRUB_HOST_ARCH
bin="$(cd "$fixture" && ./build.sh host-llvm "$tmp/output")"
test -x "$bin/clang"
test "$bin" = "$(cd "$fixture" && ./build.sh host-llvm "$tmp/output")"
test "$(wc -l < "$TEST_LOG")" = 2
grep -q -- '-DLLVM_ENABLE_PROJECTS=clang' "$TEST_LOG"
git -C "$src" -c user.name=Test -c user.email=test@example.invalid commit --allow-empty -qm newer
if (cd "$fixture" && ./build.sh host-llvm "$tmp/output") > "$tmp/error" 2>&1; then
    echo 'wrong LLVM source pin accepted' >&2; exit 1
fi
grep -q 'differs from committed pin' "$tmp/error"
echo 'Host LLVM pin, native C/C++ execution, cache and mismatched-pin controls passed'
