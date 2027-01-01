#!/usr/bin/env bash
# Isolated source-pin and launcher integration; no network or installed GRUB.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
fixture="$scratch/firmware"
src="$fixture/toolchains/grub"
mkdir -p "$src/build-aux" "$src/grub-core" "$fixture/scripts" "$fixture/src" "$scratch/bin"
cp "$root/scripts/host-sdk.bash" "$root/scripts/resolve-host-sdk.py" "$fixture/scripts/"
cp "$root/build.sh" "$fixture/"
mkdir -p "$fixture/seeds"
cp "$root/seeds/bash.sh" "$fixture/seeds/"
cp "$root/seeds/git.sh" "$fixture/seeds/"
cp "$root/scripts/build-grub-efi.bash" "$fixture/scripts/"
touch "$fixture/Makefile" "$fixture/src/Kconfig"
echo CONFIG_GRUB_HYBRID_ISO=y > "$fixture/.config"
echo CONFIG_MULTIBOOT=y > "$fixture/config.grub"
git -C "$src" init -q
git -C "$src" config user.email test@example.invalid
git -C "$src" config user.name Test
touch "$src/configure.ac" "$src/grub-core/.keep"
cat > "$src/bootstrap" <<'MOCK'
#!/bin/sh
set -eu
echo bootstrap >> "$TEST_LOG"
case "$(command -v git)" in */git-bin/git) ;; *) exit 17;; esac
git --version >/dev/null
touch configure
chmod +x configure
MOCK
cat > "$src/build-aux/whp-configure-toolchain" <<'MOCK'
#!/bin/sh
set -eu
echo "configure $*" >> "$TEST_LOG"
if [ -n "${TEST_EXPECT_SDK:-}" ]; then test "$SDKROOT" = "$TEST_EXPECT_SDK"; fi
case "$1" in
    --with-target-toolchain=llvm) test -z "${TARGET_CC-}";;
    --with-target-toolchain=gnu)
        case "$2" in
            --target=i686-elf) test "$TARGET_CC" = i686-elf-gcc ;;
            --target=x86_64-elf) test "$TARGET_CC" = x86_64-elf-gcc ;;
            *) exit 1 ;;
        esac
        command -v "$TARGET_CC" >/dev/null
        ;;
    *) exit 1 ;;
esac
for arg; do
    case "$arg" in
        --prefix=*) printf '%s\n' "${arg#*=}" > prefix ;;
        --program-prefix=*) printf '%s\n' "${arg#*=}" > platform ;;
    esac
done
test -z "${TARGET_CFLAGS-}"
MOCK
chmod +x "$src/bootstrap" "$src/build-aux/whp-configure-toolchain"
git -C "$src" add .
git -C "$src" commit -qm source
pin="$(git -C "$src" rev-parse HEAD)"
git -C "$fixture" init -q
git -C "$fixture" config user.email test@example.invalid
git -C "$fixture" config user.name Test
git -C "$fixture" add build.sh seeds/git.sh seeds/bash.sh scripts/build-grub-efi.bash scripts/host-sdk.bash scripts/resolve-host-sdk.py Makefile src/Kconfig config.grub
git -C "$fixture" update-index --add --cacheinfo "160000,$pin,toolchains/grub"
git -C "$fixture" commit -qm firmware
cat > "$scratch/bin/mkimage" <<'MOCK'
#!/usr/bin/env python3
import pathlib, struct, sys
if '--version' in sys.argv:
    print('GRUB test'); sys.exit(0)
a = sys.argv
fmt = a[a.index('-O')+1]
assert pathlib.Path(a[a.index('-d')+1], 'moddep.lst').is_file()
d = bytearray(512)
d[:2] = b'MZ'
struct.pack_into('<I', d, 60, 128)
d[128:132] = b'PE\0\0'
machine, magic = (0x14c, 0x10b) if fmt == 'i386-efi' else (0x8664, 0x20b)
struct.pack_into('<H', d, 132, machine)
struct.pack_into('<H', d, 152, magic)
struct.pack_into('<H', d, 220, 10)
pathlib.Path(a[a.index('-o')+1]).write_bytes(d)
MOCK
chmod +x "$scratch/bin/mkimage"
cat > "$scratch/bin/make" <<'MOCK'
#!/bin/sh
set -eu
if [ "$1" = --version ]; then echo 'GNU Make test'; exit; fi
if [ -f prefix ]; then
    echo "make $*" >> "$TEST_LOG"
    case "$1" in
        DESTDIR=*)
            p="$(cat platform)"
            target="${1#DESTDIR=}$(cat prefix)"
            mkdir -p "$target/bin" "$target/lib/grub/${p%-}"
            cp "$TEST_MKIMAGE" "$target/bin/${p}grub-mkimage"
            touch "$target/lib/grub/${p%-}/moddep.lst"
            ;;
    esac
else
    echo "payload $*" >> "$TEST_LOG"
    case " $* " in *" olddefconfig "*) test "${TEST_FAIL_OLDDEFCONFIG:-0}" = 0 || exit 23;; esac
    if [ -n "${TEST_EXPECT_SDK:-}" ]; then test "$SDKROOT" = "$TEST_EXPECT_SDK"; fi
    for arg; do case "$arg" in OUT=*) out="${arg#*=}";; esac; done
    mkdir -p "$out"
    touch "$out/bios.bin.elf" "$out/vgabios.bin"
fi
MOCK
chmod +x "$scratch/bin/make"
for tool in clang ld.lld llvm-objcopy llvm-strip llvm-nm llvm-ranlib cc; do
    printf '#!/bin/sh\necho "%s mock version"\n' "$tool" > "$scratch/bin/$tool"
    chmod +x "$scratch/bin/$tool"
done
cat > "$fixture/scripts/build-seabios-hybrid-iso.bash" <<'MOCK'
#!/bin/bash
set -eu
source "$1"
test -x "$GRUB_I386_MKIMAGE" && test -x "$GRUB_X86_64_MKIMAGE"
test -f "$GRUB_I386_MODULE_DIR/moddep.lst" && test -f "$GRUB_X86_64_MODULE_DIR/moddep.lst"
test "$GRUB_SOURCE_REVISION" = "$TEST_PIN"
test -f "$2"
printf 'ISO from both pinned tools\n' > "$3"
MOCK
export SEABIOS_BUILD_BASH="$(command -v bash)"
export PATH="$scratch/bin:$PATH" TEST_LOG="$scratch/log" TEST_MKIMAGE="$scratch/bin/mkimage"
export GRUB_TARGET_TOOLCHAIN=llvm GRUB_HOST_CC="$scratch/bin/cc" GRUB_HOST_CXX="$scratch/bin/cc"
export TEST_PIN="$pin" MAKE="$scratch/bin/make" SEABIOS_AUTO_PULL=0 GRUB_LLVM_BIN="$scratch/bin"
export GRUB_SOURCE_AUTO_INIT=0 TARGET_CFLAGS=stale
(
    cd "$fixture"
    # An abandoned root tools.env must not override the source-pinned default.
    printf 'GRUB_SOURCE_REVISION=stale\n' > tools.env
    # Default menu path selects the source build, not PATH GRUB.
    ./build.sh OUT=out/
    test -s out/whp-seabios-hybrid.iso
    test -s out/grub-tools/tools.env
    grep -Fxq GRUB_SOURCE_REVISION=stale tools.env
    grep -Fxq CONFIG_GRUB_HYBRID_ISO=y .config
    grep -q -- '--target=i386-none-elf' "$TEST_LOG"
    grep -q -- '--target=x86_64-none-elf' "$TEST_LOG"
    test "$(grep -c '^configure ' "$TEST_LOG")" = 2
    ./build.sh OUT=out/
    test "$(grep -c '^configure ' "$TEST_LOG")" = 2
    # Explicit trusted input remains supported; it must not bootstrap again.
    GRUB_ISO_TOOL_CONFIG=out/grub-tools/tools.env ./build.sh OUT=explicit/
    test -s explicit/whp-seabios-hybrid.iso
    test ! -e explicit/grub-tools
    test "$(grep -c '^configure ' "$TEST_LOG")" = 2
    # GNU mode selects both cross compilers and does not reuse LLVM outputs.
    cat > scripts/build-cross-gcc.bash <<'MOCK_GCC'
#!/bin/bash
set -eu
dir="$1/$2/bin"
mkdir -p "$dir"
test -x "$CROSS_GCC_HOST_CC" && test -x "$CROSS_GCC_HOST_CXX"
if [ -n "${TEST_EXPECT_SDK:-}" ]; then test "$SDKROOT" = "$TEST_EXPECT_SDK"; fi
for tool in gcc as ld objcopy objdump strip nm ranlib cpp; do
    printf '#!/bin/sh\nif [ "$1" = --dumpmachine ] || [ "$1" = -dumpmachine ]; then echo "%s"; else echo "GNU fixture version"; fi\n' "$2" > "$dir/$2-$tool"
    chmod +x "$dir/$2-$tool"
done
printf '%s\n' "$dir/$2-"
MOCK_GCC
    GRUB_TARGET_TOOLCHAIN=gnu ./build.sh grub-tools out/grub-tools
    grep -q -- '--with-target-toolchain=gnu --target=i686-elf' "$TEST_LOG"
    grep -q -- '--with-target-toolchain=gnu --target=x86_64-elf' "$TEST_LOG"
    grep -Fxq GRUB_TARGET_TOOLCHAIN=gnu out/grub-tools/tools.env
    test "$(grep -c '^configure ' "$TEST_LOG")" = 4
    test -s out/grub-tools/firmware-cross-prefix.path
    test -s out/grub-tools/host-cc.path
    GRUB_TARGET_TOOLCHAIN=llvm ./build.sh grub-tools out/grub-tools
    test ! -e out/grub-tools/firmware-cross-prefix.path
    test "$(grep -c '^configure ' "$TEST_LOG")" = 4
    cat > scripts/build-host-llvm.bash <<'MOCK_HOST'
#!/bin/bash
set -eu
mkdir -p "$1/bin"
for tool in clang clang++; do
    printf '#!/bin/sh\necho "clang native fixture"\n' > "$1/bin/$tool"
    chmod +x "$1/bin/$tool"
done
printf '%s\n' "$1/bin"
MOCK_HOST
    (
        unset GRUB_TARGET_TOOLCHAIN GRUB_HOST_CC GRUB_HOST_CXX
        ./build.sh OUT=split/
        grep -Fxq GRUB_TARGET_TOOLCHAIN=gnu split/grub-tools/tools.env
        test -s split/whp-seabios-hybrid.iso
        grep -F 'payload ' "$TEST_LOG" | grep -F 'HOSTCC=' | grep -F 'CROSS_PREFIX=' | grep -F '/split/grub-tools/'
    )
    test "$(grep -c '^configure ' "$TEST_LOG")" = 6
    mkdir -p "$scratch/darwin" "$scratch/sdk path/usr/include" "$scratch/sdk path/usr/lib"
    touch "$scratch/sdk path/usr/include/stdio.h" "$scratch/sdk path/usr/lib/libSystem.tbd"
    printf '{"CanonicalName":"macosx26.2"}\n' > "$scratch/sdk path/SDKSettings.json"
    cat > "$scratch/darwin/uname" <<'MOCK_UNAME'
#!/bin/sh
case "$1" in -s) echo Darwin;; -m) echo arm64;; *) exit 2;; esac
MOCK_UNAME
    printf '#!/bin/sh\necho arm64e\n' > "$scratch/darwin/lipo"
    chmod +x "$scratch/darwin/"*
    (
        unset GRUB_TARGET_TOOLCHAIN GRUB_HOST_CC GRUB_HOST_CXX SDKROOT
        export PATH="$scratch/darwin:$PATH" GRUB_HOST_ARCH=arm64e
        export WHP_HOST_SYSROOT="$scratch/sdk path" TEST_EXPECT_SDK="$scratch/sdk path"
        ./build.sh OUT=darwin-split/
        test -s darwin-split/whp-seabios-hybrid.iso
        test "$(cat darwin-split/grub-tools/host-sdk.path)" = "$TEST_EXPECT_SDK"
    )
    test "$(grep -c '^configure ' "$TEST_LOG")" = 8
    # A failed normalization after config deletion must not leave a valid stamp.
    rm out/grub-payload/.config
    if TEST_FAIL_OLDDEFCONFIG=1 ./build.sh grub-payload OUT=out/grub-payload/ > "$scratch/bad" 2>&1; then
        echo "accepted failed olddefconfig" >&2; exit 1
    fi
    test ! -e out/grub-payload/.config.source
    ./build.sh grub-payload OUT=out/grub-payload/
    test -s out/grub-payload/.config.source
    # Changing the revision, without moving the parent pin, fails closed.
    git -C toolchains/grub commit --allow-empty -qm newer
    if ./build.sh grub-tools out/grub-tools > "$scratch/bad" 2>&1; then
        echo "accepted a mismatched source pin" >&2; exit 1
    fi
    grep -q 'differs from the pinned revision' "$scratch/bad"
    test -s out/whp-seabios-hybrid.iso
    next_pin="$(git -C toolchains/grub rev-parse HEAD)"
    git -C toolchains/grub checkout -q --detach "$pin"
    git update-index --cacheinfo "160000,$next_pin,toolchains/grub"
    git commit -qm updated-firmware-pin
    # New committed gitlink, stale detached checkout: advance exactly to
    # the new pin and invalidate both cached EFI toolchains.
    export GRUB_SOURCE_AUTO_INIT=1 TEST_PIN="$next_pin"
    ./build.sh OUT=out/
    test "$(git -C toolchains/grub rev-parse HEAD)" = "$next_pin"
    grep -Fxq "GRUB_SOURCE_REVISION=$next_pin" out/grub-tools/tools.env
    test "$(grep -c '^configure ' "$TEST_LOG")" = 10
    # A newer detached checkout and a staged-only gitlink are protected.
    git -C toolchains/grub commit --allow-empty -qm unpinned
    newer="$(git -C toolchains/grub rev-parse HEAD)"
    if ./build.sh grub-tools out/grub-tools > "$scratch/bad" 2>&1; then
        echo "rewound a newer GRUB checkout" >&2; exit 1
    fi
    grep -q 'not a fast-forward' "$scratch/bad"
    test "$(git -C toolchains/grub rev-parse HEAD)" = "$newer"
    git update-index --cacheinfo "160000,$newer,toolchains/grub"
    if ./build.sh grub-tools out/grub-tools > "$scratch/bad" 2>&1; then
        echo "accepted staged-only pin" >&2; exit 1
    fi
    grep -q 'staged GRUB gitlink differs' "$scratch/bad"
)
echo 'Pinned dual-architecture source launcher, cache, fast-forward and revision guards passed'
