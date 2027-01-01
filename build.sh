#!/bin/sh
# Standalone SeaBIOS launcher. Host configuration and x86 ROM tools are
# intentionally independent; never install or replace a tool automatically.
set -eu

die() {
    printf 'SeaBIOS: %s\n' "$*" >&2
    exit 1
}

usage() {
    cat <<'USAGE'
Usage: ./build.sh [build|menuconfig|configure-build|olddefconfig|help] [make options or VAR=value ...]
  build            Build the configured x86 firmware (default).
  menuconfig       Open the native host configuration menu only.
  configure-build  Open menuconfig, then build after it exits successfully.
  olddefconfig     Apply Kconfig defaults without a terminal.
  help             Show this help without needing any build tools.

Examples:
  ./build.sh menuconfig
  ./build.sh configure-build -j2 CROSS_PREFIX=i686-elf-
  ./build.sh build OUT=out-custom/ KCONFIG_CONFIG=.config-custom
  MAKE=gmake HOSTCC=clang ./build.sh menuconfig

MAKE may name a GNU Make executable. HOSTCC and HOST_CURSES_* select host
tools. CROSS_PREFIX selects firmware tools; on non-x86-ELF hosts the
launcher searches complete x86 ELF toolchains on PATH, or accepts an explicit
CROSS_PREFIX or explicit firmware CC/AS/LD/OBJCOPY/OBJDUMP/NM/STRIP/CPP
assignments. No package installation, QEMU checkout or disk image is needed.
USAGE
}

mode=build
case "${1-}" in
    build|menuconfig|configure-build|olddefconfig) mode=$1; shift ;;
    help|-h|--help) usage; exit 0 ;;
    ''|-*|*=*) ;;
    *) die "unknown action '$1' (see ./build.sh help)" ;;
esac

root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || die "cannot locate source directory"
cd "$root"
test -f Makefile && test -f src/Kconfig || die "SeaBIOS source tree not found"

is_gnu_make() {
    command -v "$1" >/dev/null 2>&1 || return 1
    version=$("$1" --version 2>/dev/null) || return 1
    case "$version" in GNU\ Make\ *) return 0 ;; *) return 1 ;; esac
}

if [ "${MAKE+x}" = x ]; then
    test -n "$MAKE" && is_gnu_make "$MAKE" || die "MAKE must name a usable GNU Make executable"
    make_tool=$MAKE
else
    make_tool=
    for candidate in gmake make; do
        if is_gnu_make "$candidate"; then
            make_tool=$candidate
            break
        fi
    done
    test -n "$make_tool" || die "GNU Make is required; set MAKE to its executable"
fi

# Capture explicit choices without eval or shell-word splitting. Last make
# assignment wins, and command-line choices outrank environment defaults.
cross=${CROSS_PREFIX-}
cross_set=${CROSS_PREFIX+x}
out=${OUT-out/}
cc_set=${CC+x}
as_set=${AS+x}
ld_set=${LD+x}
objcopy_set=${OBJCOPY+x}
objdump_set=${OBJDUMP+x}
nm_set=${NM+x}
strip_set=${STRIP+x}
cpp_set=${CPP+x}
for arg do
    case "$arg" in
        CROSS_PREFIX=*) cross=${arg#*=}; cross_set=x ;;
        OUT=*) out=${arg#*=} ;;
        CC=*) cc_set=x ;;
        AS=*) as_set=x ;;
        LD=*) ld_set=x ;;
        OBJCOPY=*) objcopy_set=x ;;
        OBJDUMP=*) objdump_set=x ;;
        NM=*) nm_set=x ;;
        STRIP=*) strip_set=x ;;
        CPP=*) cpp_set=x ;;
    esac
done

test -n "$out" || die "OUT must name an output directory"
# Makefile firmware artifact paths concatenate OUT with the relative filename.
out=${out%/}/
set -- "$@" "OUT=$out"

# Preserve explicit environment firmware tool choices: Makefile defaults for
# binutils would otherwise override them. Keep command-line choices last.
if [ "${CC+x}" = x ]; then set -- "CC=$CC" "$@"; fi
if [ "${AS+x}" = x ]; then set -- "AS=$AS" "$@"; fi
if [ "${LD+x}" = x ]; then set -- "LD=$LD" "$@"; fi
if [ "${OBJCOPY+x}" = x ]; then set -- "OBJCOPY=$OBJCOPY" "$@"; fi
if [ "${OBJDUMP+x}" = x ]; then set -- "OBJDUMP=$OBJDUMP" "$@"; fi
if [ "${NM+x}" = x ]; then set -- "NM=$NM" "$@"; fi
if [ "${STRIP+x}" = x ]; then set -- "STRIP=$STRIP" "$@"; fi
if [ "${CPP+x}" = x ]; then set -- "CPP=$CPP" "$@"; fi

if [ "$mode" = menuconfig ] || [ "$mode" = configure-build ]; then
    test -t 0 && test -t 1 || die "menuconfig requires an interactive terminal; use olddefconfig for scripts"
    "$make_tool" "$@" menuconfig
    [ "$mode" = configure-build ] || exit 0
elif [ "$mode" = olddefconfig ]; then
    exec "$make_tool" "$@" olddefconfig
fi

# Only a ROM build requires x86 compilation and ELF linking.
complete_prefix() {
    for tool in gcc as ld objcopy objdump nm strip cpp; do
        command -v "$1$tool" >/dev/null 2>&1 || return 1
    done
    machine=$("$1gcc" -dumpmachine 2>/dev/null) || return 1
    case "$machine" in
        i[3-6]86-*-elf*|i[3-6]86-elf*|x86_64-*-elf*|x86_64-elf*|i[3-6]86-*-linux*|x86_64-*-linux*|i[3-6]86-linux*|x86_64-linux*) return 0 ;;
        *) return 1 ;;
    esac
}

if [ "$cross_set" = x ]; then
    # An explicit prefix, even empty, is authoritative; Makefile validates it.
    set -- "$@" "CROSS_PREFIX=$cross"
elif [ "$cc_set$as_set$ld_set$objcopy_set$objdump_set$nm_set$strip_set$cpp_set" = xxxxxxxx ]; then
    # Complete caller-supplied toolchain. Preserve it unchanged.
    :
else
    case "$(uname -s):$(uname -m)" in
        Linux:i[3-6]86|Linux:x86_64|Linux:amd64) ;;
        *)
            for candidate in i386-elf- i686-elf- x86_64-elf- i686-linux-gnu- x86_64-linux-gnu-; do
                if complete_prefix "$candidate"; then
                    cross=$candidate
                    break
                fi
            done
            test -n "$cross" || die "no complete x86 ELF firmware toolchain found; set CROSS_PREFIX or all firmware tool executables (menuconfig needs neither)"
            set -- "$@" "CROSS_PREFIX=$cross"
            ;;
    esac
fi

exec "$make_tool" "$@" all
