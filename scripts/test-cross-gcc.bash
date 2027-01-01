#!/usr/bin/env bash
# Local Git fixtures exercise exact pins, build stage order and real ELF links.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fixture="$tmp/firmware"
mkdir -p "$fixture"/{scripts,seeds,src,toolchains}
cp "$root/scripts/build-cross-gcc.bash" "$fixture/scripts/"
cp "$root/scripts/host-sdk.bash" "$root/scripts/resolve-host-sdk.py" "$fixture/scripts/"
cp "$root/build.sh" "$fixture/"
cp "$root/seeds/bash.sh" "$fixture/seeds/"
cp "$root/seeds/git.sh" "$fixture/seeds/"
touch "$fixture/Makefile" "$fixture/src/Kconfig"
git -C "$fixture" init -q
git -C "$fixture" -c user.name=Test -c user.email=test@example.invalid add .
for module in gcc binutils-gdb; do
    src="$fixture/toolchains/$module"
    mkdir "$src"
    git -C "$src" init -q
    cat > "$src/configure" <<'MOCK'
#!/bin/sh
set -eu
# Real out-of-tree configure rejects an in-source configuration.
test ! -e "$(dirname "$0")/config.status" || exit 19
for arg; do
    case "$arg" in
        --prefix=*) printf '%s\n' "${arg#*=}" > prefix ;;
        --target=*) printf '%s\n' "${arg#*=}" > target ;;
    esac
done
printf '%s %s\n' "$(basename "$(dirname "$0")")" "$*" >> "$TEST_LOG"
MOCK
    chmod +x "$src/configure"
    printf "config.status\n" > "$src/.gitignore"
    git -C "$src" add .
    git -C "$src" -c user.name=Test -c user.email=test@example.invalid commit -qm source
    printf "stale in-source configuration\n" > "$src/config.status"
    git -C "$fixture" update-index --add --cacheinfo "160000,$(git -C "$src" rev-parse HEAD),toolchains/$module"
done
git -C "$fixture" -c user.name=Test -c user.email=test@example.invalid commit -qm parent
cat > "$tmp/make" <<'MOCK'
#!/bin/sh
set -eu
if [ "$1" = --version ]; then echo 'GNU Make fixture'; exit; fi
printf '%s %s\n' "$(basename "$PWD")" "$*" >> "$TEST_LOG"
p=$(cat prefix); t=$(cat target)
case "$1" in
    install-binutils)
        mkdir -p "$p/bin"
        for tool in as ld ar ranlib nm objcopy objdump strip; do ln -s "$(command -v "$tool")" "$p/bin/$t-$tool"; done
        if [ "${TEST_BAD_RANLIB:-0}" = 1 ]; then
            ranlib=$(command -v ranlib)
            rm "$p/bin/$t-ranlib"
            printf '#!/bin/sh\n[ "$1" != --version ] || exit 1\nexec "%s" "$@"\n' "$ranlib" > "$p/bin/$t-ranlib"
            chmod +x "$p/bin/$t-ranlib"
        fi ;;
    install-gcc)
        test -x "$p/bin/$t-ld"
        width=64
        if [ "$t" = i686-elf ]; then width=32; fi
        printf '#!/bin/sh\nexec gcc -m%s -no-pie "$@"\n' "$width" > "$p/bin/$t-gcc"
        chmod +x "$p/bin/$t-gcc" ;;
esac
MOCK
chmod +x "$tmp/make"
export SEABIOS_BUILD_BASH="$(command -v bash)"
export TEST_LOG="$tmp/log" MAKE="$tmp/make" SEABIOS_AUTO_PULL=0 CROSS_GCC_SOURCE_AUTO_INIT=0
for target in i686-elf x86_64-elf; do
    prefix="$(cd "$fixture" && sh build.sh cross-gcc "$tmp/output" "$target")"
    test -x "${prefix}gcc"
    test "$prefix" = "$(cd "$fixture" && sh build.sh cross-gcc "$tmp/output" "$target")"
done
test "$(grep -c '^gcc --target=' "$TEST_LOG")" = 2
test "$(grep -c '^binutils-gdb --target=' "$TEST_LOG")" = 2
grep -q -- '--enable-languages=c --without-headers --disable-bootstrap --disable-multilib' "$TEST_LOG"
grep -q 'all-gcc all-target-libgcc' "$TEST_LOG"
grep -q 'all-binutils all-gas all-ld' "$TEST_LOG"
if (cd "$fixture" && TEST_BAD_RANLIB=1 sh build.sh cross-gcc "$tmp/bad-output" i686-elf) >"$tmp/error" 2>&1; then
    echo 'failed ranlib version accepted' >&2; exit 1
fi
grep -q 'failed tool/version validation before GCC build' "$tmp/error"
test "$(grep -c '^gcc --target=' "$TEST_LOG")" = 2
git -C "$fixture/toolchains/gcc" -c user.name=Test -c user.email=test@example.invalid commit --allow-empty -qm newer
if (cd "$fixture" && sh build.sh cross-gcc "$tmp/output" i686-elf) >"$tmp/error" 2>&1; then
    echo 'wrong pin accepted' >&2; exit 1
fi
grep -q 'differs from committed pin' "$tmp/error"
for module in gcc binutils-gdb; do
    grep -Fxq 'stale in-source configuration' "$fixture/toolchains/$module/config.status"
done
echo 'Cross-GCC pin, stage order, cache, and real ELF32/ELF64 link fixtures passed'
