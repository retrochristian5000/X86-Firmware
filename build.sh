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
Usage: ./build.sh [build|menuconfig|menuconfig-diagnose|configure-build|olddefconfig|grub-payload|grub-tools|host-bash|host-llvm|cross-gcc|grub-iso|grub-usb|grub-media|grub-write-usb|grub-burn-iso|update|help] [make options or VAR=value ...]
  build            Build the configured x86 firmware (default).
  menuconfig       Open the native host configuration menu only.
  menuconfig-diagnose  Report terminal/curses capabilities without reading or saving configuration.
  configure-build  Open menuconfig, then build after it exits successfully.
  olddefconfig     Apply Kconfig defaults without a terminal.
  grub-payload     Build Multiboot ELF and framebuffer VGA ROM in out/grub-payload/.
  host-bash        Build only the pinned native GNU Bash into OUTPUT_DIRECTORY.
  host-llvm        Build only pinned native Clang/C++ and headers into OUTPUT_DIRECTORY.
  cross-gcc        Build pinned freestanding C cross-GCC: OUTPUT_DIRECTORY TARGET.
  grub-tools       Build pinned IA32 and x86-64 GRUB EFI tools into OUTPUT_DIRECTORY.
  grub-iso         Assemble a dual-UEFI ISO from TOOL_CONFIG PAYLOAD OUTPUT_ISO.
  grub-usb         Assemble a raw GPT USB disk from TOOL_CONFIG PAYLOAD OUTPUT_IMG.
  grub-media       Assemble both from TOOL_CONFIG PAYLOAD OUTPUT_ISO OUTPUT_IMG.
  grub-write-usb   Interactively write a generated disk image: IMAGE [DEVICE].
  grub-burn-iso    Interactively burn a generated ISO: IMAGE [OPTICAL_DEVICE].
  update           Fast-forward the standalone checkout without building.
  help             Show this help without needing any build tools.

Examples:
  ./build.sh menuconfig
  ./build.sh configure-build -j2 CROSS_PREFIX=i686-elf-
  ./build.sh build OUT=out-custom/ KCONFIG_CONFIG=.config-custom
  MAKE=gmake HOSTCC=clang ./build.sh menuconfig
  ./build.sh grub-payload
  ./build.sh grub-tools out/grub-tools
  ./build.sh grub-iso tools.env out/grub-payload/bios.bin.elf out/hybrid.iso
  ./build.sh grub-usb tools.env out/grub-payload/bios.bin.elf out/usb.img

MAKE may name a GNU Make executable. HOSTCC and HOST_CURSES_* select host
tools. CROSS_PREFIX selects firmware tools; on non-x86-ELF hosts the
launcher searches complete x86 ELF toolchains on PATH, or accepts an explicit
CROSS_PREFIX or explicit firmware CC/AS/LD/OBJCOPY/OBJDUMP/NM/STRIP/CPP
assignments. No package installation, QEMU checkout or disk image is needed.
Clean standalone branches automatically fast-forward from their configured
Git upstream. Dirty, detached, no-upstream and submodule checkouts are
not changed. Initialized clean detached dependencies fast-forward to their
committed gitlinks; unused toolchains remain lazy. Set SEABIOS_AUTO_PULL=0
for offline or exact-source builds. SEABIOS_GIT_SEED selects one Git
executable for source operations. On macOS, WHP_HOST_SYSROOT or SDKROOT
selects the native SDK; otherwise the active macOS SDK is discovered.
./seeds/git.sh --check reports the
validated provider. GIT or WHP_GIT_SEED may supply an existing provider.
USAGE
}

mode=build
case "${1-}" in
    build|menuconfig|menuconfig-diagnose|configure-build|olddefconfig|grub-payload|grub-tools|host-bash|host-llvm|cross-gcc|grub-iso|grub-usb|grub-media|grub-write-usb|grub-burn-iso|update) mode=$1; shift ;;
    help|-h|--help) usage; exit 0 ;;
    ''|-*|*=*) ;;
    *) die "unknown action '$1' (see ./build.sh help)" ;;
esac

root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || die "cannot locate source directory"
cd "$root"
test -f Makefile && test -f src/Kconfig || die "SeaBIOS source tree not found"

# Fail before network access if the requested UI cannot be opened.
case "$mode" in
    menuconfig|menuconfig-diagnose|configure-build)
        test -t 0 && test -t 1 || die "menuconfig requires an interactive terminal; use olddefconfig for scripts" ;;
esac

# The selected Git path is shared by the updater and its nested processes.
# Archive-only and explicit no-update builds do not need a Git seed.
if [ "${SEABIOS_AUTO_PULL-1}" = 1 ] && [ -e .git ]; then
    SEABIOS_GIT_SEED=$("$root/seeds/git.sh" --print-seed) ||
        die "Git seed selection failed; set SEABIOS_GIT_SEED or disable automatic updates"
    export SEABIOS_GIT_SEED
fi

# Follow the checked-in .gitmodules only for initialized source dependencies.
# Git's foreach supplies each module's own index gitlink and worktree root.
# An unused SDCC or GRUB checkout remains lazy; an attached, dirty, newer,
# divergent or staged checkout must never be replaced.
refresh_gitlinks() {
    [ "${SEABIOS_AUTO_PULL-1}" = 1 ] || return 0
    [ -e .git ] && [ -f .gitmodules ] || return 0
    gitlink_root=$("$SEABIOS_GIT_SEED" rev-parse --show-toplevel) || die "cannot inspect dependency checkout"
    [ "$(cd "$gitlink_root" && pwd -P)" = "$(pwd -P)" ] ||
        die "Git root does not match the SeaBIOS source directory"
    "$SEABIOS_GIT_SEED" rev-parse --verify HEAD:.gitmodules >/dev/null 2>&1 || return 0
    if ! "$SEABIOS_GIT_SEED" diff --quiet HEAD -- .gitmodules; then
        printf '%s\n' "SeaBIOS: locally modified .gitmodules; preserving dependency checkouts." >&2
        return 0
    fi
    "$SEABIOS_GIT_SEED" submodule foreach --quiet '
        warn() { printf "SeaBIOS: %s: %s\n" "$sm_path" "$*" >&2; }
        parent=$("$SEABIOS_GIT_SEED" -C "$toplevel" rev-parse HEAD) || exit 1
        pin=$("$SEABIOS_GIT_SEED" -C "$toplevel" rev-parse --verify "HEAD:$sm_path") || exit 1
        mode=$("$SEABIOS_GIT_SEED" -C "$toplevel" ls-tree HEAD -- "$sm_path" | cut -d" " -f1)
        if [ "$mode" != 160000 ] || [ "$sha1" != "$pin" ]; then
            warn "staged gitlink differs from HEAD; preserving checkout"
            exit 0
        fi
        top=$("$SEABIOS_GIT_SEED" rev-parse --show-toplevel) || exit 1
        [ "$(cd "$top" && pwd -P)" = "$(pwd -P)" ] || exit 1
        current=$("$SEABIOS_GIT_SEED" rev-parse HEAD) || exit 1
        [ "$current" != "$pin" ] || exit 0
        changes=$("$SEABIOS_GIT_SEED" status --porcelain --untracked-files=all) || exit 1
        if [ -n "$changes" ] || "$SEABIOS_GIT_SEED" symbolic-ref -q HEAD >/dev/null; then
            warn "local changes or development branch; preserving checkout"
            exit 0
        fi
        if ! "$SEABIOS_GIT_SEED" cat-file -e "$pin^{commit}" 2>/dev/null; then
            "$SEABIOS_GIT_SEED" fetch --no-tags --no-recurse-submodules origin "$pin" ||
                { warn "cannot fetch pinned source; preserving checkout"; exit 0; }
        fi
        if ! "$SEABIOS_GIT_SEED" merge-base --is-ancestor "$current" "$pin" &&
           ! "$SEABIOS_GIT_SEED" merge-base --is-ancestor "$pin" "$current" &&
           [ "$("$SEABIOS_GIT_SEED" rev-parse --is-shallow-repository)" = true ]; then
            for depth in 64 256 1024; do
                "$SEABIOS_GIT_SEED" fetch --deepen="$depth" --no-tags --no-recurse-submodules origin "$pin" ||
                    { warn "cannot deepen pinned history; preserving checkout"; exit 0; }
                if "$SEABIOS_GIT_SEED" merge-base --is-ancestor "$current" "$pin" ||
                   "$SEABIOS_GIT_SEED" merge-base --is-ancestor "$pin" "$current"; then break; fi
            done
        fi
        if ! "$SEABIOS_GIT_SEED" merge-base --is-ancestor "$current" "$pin"; then
            warn "not a proven fast-forward; preserving checkout"
            exit 0
        fi
        [ "$("$SEABIOS_GIT_SEED" -C "$toplevel" rev-parse HEAD)" = "$parent" ] &&
        [ "$("$SEABIOS_GIT_SEED" -C "$toplevel" rev-parse ":$sm_path")" = "$pin" ] &&
        [ "$("$SEABIOS_GIT_SEED" rev-parse HEAD)" = "$current" ] &&
        [ -z "$("$SEABIOS_GIT_SEED" status --porcelain --untracked-files=all)" ] &&
        ! "$SEABIOS_GIT_SEED" symbolic-ref -q HEAD >/dev/null || exit 1
        "$SEABIOS_GIT_SEED" checkout --detach --no-overwrite-ignore "$pin" || exit 1
        [ "$("$SEABIOS_GIT_SEED" rev-parse HEAD)" = "$pin" ] || exit 1
        warn "refreshed to committed gitlink $pin"
    ' >&2 || die "cannot safely refresh initialized dependency checkouts"
}

# A standalone checkout may advance only along its configured upstream.
# Never advance a QEMU-owned firmware gitlink, detach HEAD, stash edits,
# overwrite ignored files, or silently build stale sources after a failed fetch.
auto_pull() {
    case "${SEABIOS_AUTO_PULL-1}" in
        0) return 0 ;;
        1) ;;
        *) die "SEABIOS_AUTO_PULL must be 0 or 1" ;;
    esac

    if [ ! -e .git ]; then
        printf '%s\n' "SeaBIOS: no standalone Git checkout; using existing sources." >&2
        return 0
    fi
    git_root=$("$SEABIOS_GIT_SEED" rev-parse --show-toplevel 2>/dev/null) ||
        die "cannot read Git checkout"
    [ "$(cd "$git_root" && pwd -P)" = "$(pwd -P)" ] ||
        die "Git root does not match the SeaBIOS source directory"
    superproject=$("$SEABIOS_GIT_SEED" rev-parse --show-superproject-working-tree) ||
        die "cannot determine Git superproject"
    if [ -n "$superproject" ]; then
        printf '%s\n' "SeaBIOS: preserving superproject's pinned firmware revision." >&2
        return 0
    fi
    if ! branch=$("$SEABIOS_GIT_SEED" symbolic-ref --quiet --short HEAD); then
        printf '%s\n' "SeaBIOS: detached HEAD; preserving the selected revision." >&2
        return 0
    fi
    if ! "$SEABIOS_GIT_SEED" rev-parse --verify '@{upstream}' >/dev/null 2>&1; then
        printf '%s\n' "SeaBIOS: no configured upstream; preserving current branch." >&2
        return 0
    fi
    # A nested checkout may already contain the commit the upstream parent
    # is about to record. Treating that as a tracked parent edit creates a
    # deadlock: the parent can never acquire the matching gitlink. Inspect
    # parent files separately, but still protect every staged gitlink.
    changes=$("$SEABIOS_GIT_SEED" status --porcelain --untracked-files=no --ignore-submodules=all) ||
        die "cannot inspect tracked Git changes"
    staged=$("$SEABIOS_GIT_SEED" diff --cached --name-only --ignore-submodules=none --) ||
        die "cannot inspect staged Git changes"
    if [ -n "$changes" ] || [ -n "$staged" ]; then
        printf '%s\n' "SeaBIOS: tracked local changes; skipping automatic update." >&2
        return 0
    fi

    remote=$("$SEABIOS_GIT_SEED" config --get "branch.$branch.remote") || die "missing upstream remote"
    merge_ref=$("$SEABIOS_GIT_SEED" config --get "branch.$branch.merge") || die "missing upstream ref"
    old_head=$("$SEABIOS_GIT_SEED" rev-parse HEAD) || die "cannot read current commit"
    printf 'SeaBIOS: checking %s (%s) for a fast-forward update.\n' "$remote" "$merge_ref" >&2
    "$SEABIOS_GIT_SEED" fetch --no-tags --no-recurse-submodules -- "$remote" "$merge_ref" ||
        die "Git fetch failed; set SEABIOS_AUTO_PULL=0 to intentionally use local sources"
    new_head=$("$SEABIOS_GIT_SEED" rev-parse --verify 'FETCH_HEAD^{commit}') || die "cannot read fetched commit"
    # This is the fetch+merge equivalent of pull --ff-only, with additional
    # protection for ignored local .config and build files.
    "$SEABIOS_GIT_SEED" -c submodule.recurse=false merge --ff-only --no-autostash --no-overwrite-ignore "$new_head" >&2 ||
        die "cannot safely fast-forward; resolve Git state or use SEABIOS_AUTO_PULL=0"
    if [ "$("$SEABIOS_GIT_SEED" rev-parse HEAD)" != "$old_head" ]; then
        refresh_gitlinks
        # The update can replace this script as well. Re-enter the new source
        # exactly once with the same action and arguments.
        if [ "$mode" != update ]; then
            SEABIOS_AUTO_PULL=0 exec "$root/build.sh" "$mode" "$@"
        fi
    fi
}

refresh_gitlinks
auto_pull "$@"
[ "$mode" != update ] || exit 0

# Media assembly is independent of Make, compiler, and QEMU sources.
case "$mode" in
    grub-iso)
        [ "$#" -eq 3 ] || die "grub-iso needs TOOL_CONFIG PAYLOAD OUTPUT_ISO"
        exec "$root/seeds/bash.sh" "$root/scripts/build-seabios-hybrid-iso.bash" "$@" ;;
    grub-usb)
        [ "$#" -eq 3 ] || die "grub-usb needs TOOL_CONFIG PAYLOAD OUTPUT_IMG"
        exec "$root/seeds/bash.sh" "$root/scripts/build-seabios-hybrid-iso.bash" --usb "$@" ;;
    grub-media)
        [ "$#" -eq 4 ] || die "grub-media needs TOOL_CONFIG PAYLOAD OUTPUT_ISO OUTPUT_IMG"
        exec "$root/seeds/bash.sh" "$root/scripts/build-seabios-hybrid-iso.bash" --both "$@" ;;
    grub-write-usb|grub-burn-iso)
        [ "$#" -eq 1 ] || [ "$#" -eq 2 ] || die "$mode needs IMAGE [DEVICE]"
        [ -t 0 ] && [ -t 1 ] || die "physical media delivery requires an interactive terminal"
        if [ "$mode" = grub-write-usb ]; then kind=usb; else kind=optical; fi
        exec "${PYTHON-python3}" "$root/scripts/write-grub-media.py" "$kind" "$@" ;;
esac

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

if [ "$mode" = host-bash ]; then
    [ "$#" -eq 1 ] || die "host-bash needs OUTPUT_DIRECTORY"
    MAKE="$make_tool" exec python3 "$root/scripts/build-host-bash.py" "$1"
fi

# A source build gets one verified native shell, reused for nested stages.
# An explicit already-built shell is allowed; normal ROM/config-only builds
# do not fetch or compile the Bash fork.
select_build_shell() {
    if [ "${SEABIOS_BUILD_BASH+x}" != x ]; then
        SEABIOS_BUILD_BASH=$(MAKE="$make_tool" python3 "$root/scripts/build-host-bash.py" "$1") ||
            die "pinned native Bash bootstrap failed"
    fi
    test -n "$SEABIOS_BUILD_BASH" || die "SEABIOS_BUILD_BASH must name an executable"
    export SEABIOS_BUILD_BASH
    SEABIOS_BUILD_BASH=$("$root/seeds/bash.sh" --print-bash) ||
        die "selected build Bash failed its capability check"
    WHP_BUILD_BASH=$SEABIOS_BUILD_BASH
    CONFIG_SHELL=${CONFIG_SHELL:-$SEABIOS_BUILD_BASH}
    # A seed under /usr/bin or Homebrew does not authorize moving all its
    # neighboring tools ahead of PATH. Reuse PATH when it already selects
    # the same shell; otherwise expose only bash through a private route.
    current_bash=$(command -v bash 2>/dev/null || true)
    if [ -z "$current_bash" ] || ! [ "$current_bash" -ef "$SEABIOS_BUILD_BASH" ]; then
        bash_route=$(python3 "$root/scripts/route-host-bash.py" "$1" "$SEABIOS_BUILD_BASH") ||
            die "cannot route selected Bash"
        PATH="$bash_route:$PATH"
    fi
    export SEABIOS_BUILD_BASH WHP_BUILD_BASH CONFIG_SHELL PATH
    unset BASH_ENV ENV POSIXLY_CORRECT
}

if [ "$mode" = host-llvm ]; then
    [ "$#" -eq 1 ] || die "host-llvm needs OUTPUT_DIRECTORY"
    select_build_shell "$1/host-bash"
    exec "$root/seeds/bash.sh" "$root/scripts/build-host-llvm.bash" "$1"
fi

if [ "$mode" = cross-gcc ]; then
    [ "$#" -eq 2 ] || die "cross-gcc needs OUTPUT_DIRECTORY TARGET"
    select_build_shell "$1/host-bash"
    MAKE="$make_tool" exec "$root/seeds/bash.sh" "$root/scripts/build-cross-gcc.bash" "$@"
fi

if [ "$mode" = grub-tools ]; then
    [ "$#" -eq 1 ] || die "grub-tools needs OUTPUT_DIRECTORY"
    select_build_shell "$1/host-bash"
    MAKE="$make_tool" exec "$root/seeds/bash.sh" "$root/scripts/build-grub-efi.bash" "$1"
fi

# Capture explicit choices without eval or shell-word splitting. Last make
# assignment wins, and command-line choices outrank environment defaults.
cross=${CROSS_PREFIX-}
cross_set=${CROSS_PREFIX+x}
if [ "$mode" = grub-payload ]; then
    out=${OUT-out/grub-payload/}
    [ "${KCONFIG_CONFIG+x}" != x ] ||
        die "grub-payload uses its own OUT/.config; use OUT to choose its directory"
else
    out=${OUT-out/}
fi
selected_config=${KCONFIG_CONFIG-.config}
cc_set=${CC+x}
hostcc_set=${HOSTCC+x}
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
        KCONFIG_CONFIG=*)
            [ "$mode" != grub-payload ] ||
                die "grub-payload uses its own OUT/.config; set OUT instead"
            selected_config=${arg#*=} ;;
        CC=*) cc_set=x ;;
        HOSTCC=*) hostcc_set=x ;;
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
elif [ "$mode" = menuconfig-diagnose ]; then
    exec "$make_tool" "$@" menuconfig-diagnose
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

# The saved Kconfig option is an independent launcher output choice.
# Do not compile an unrelated standard ROM first, or rewrite its .config.
want_iso=0
want_usb=0
if [ "$mode" != grub-payload ] && [ -f "$selected_config" ]; then
    if grep -qx 'CONFIG_GRUB_HYBRID_ISO=y' "$selected_config"; then want_iso=1; fi
    if grep -qx 'CONFIG_GRUB_USB_DISK=y' "$selected_config"; then want_usb=1; fi
fi
if [ "$want_iso" = 1 ] || [ "$want_usb" = 1 ]; then
    grub_config=${GRUB_ISO_TOOL_CONFIG-}
    if [ "${GRUB_ISO_TOOL_CONFIG+x}" = x ]; then
        [ -f "$grub_config" ] ||
            die "GRUB_ISO_TOOL_CONFIG does not name a file: $grub_config"
    fi
    grub_out="${out}grub-payload/"
    iso=${GRUB_ISO_OUTPUT-${out}whp-seabios-hybrid.iso}
    usb=${GRUB_USB_OUTPUT-${out}whp-seabios-usb.img}
    [ "$want_iso" = 0 ] || [ -n "$iso" ] || die "GRUB_ISO_OUTPUT must name an ISO file"
    [ "$want_usb" = 0 ] || [ -n "$usb" ] || die "GRUB_USB_OUTPUT must name a USB image file"
    for arg do
        shift
        case "$arg" in
            OUT=*|KCONFIG_CONFIG=*) ;; # dedicate the payload configuration
            -n|--just-print|--dry-run|--recon)
                printf '%s\n' "SeaBIOS: would build GRUB payload $grub_out"
                if [ "$want_iso" = 1 ]; then printf '%s\n' "ISO $iso"; fi
                if [ "$want_usb" = 1 ]; then printf '%s\n' "USB image $usb"; fi
                exit 0 ;;
            *) set -- "$@" "$arg" ;;
        esac
    done
    mkdir -p "$out"
    # The pinned fork is the default. An explicit tools.env, or an
    # explicit installed-provider choice, is the compatibility lane.
    case "${GRUB_ISO_PROVIDER-source}" in source|installed) ;;
        *) die "GRUB_ISO_PROVIDER must be source or installed" ;;
    esac
    generated_source=0
    if [ "${GRUB_ISO_TOOL_CONFIG+x}" != x ]; then
        if [ "${GRUB_ISO_PROVIDER-source}" = source ]; then
            select_build_shell "${out}grub-tools/host-bash"
            MAKE="$make_tool" SEABIOS_AUTO_PULL=0 "$root/build.sh" grub-tools "${out}grub-tools"
            grub_config="${out}grub-tools/tools.env"
            generated_source=1
        else
            temporary_config=$(mktemp "${out}.grub-tools.XXXXXX")
            grub_config=$temporary_config
            trap 'rm -f "$temporary_config"' EXIT
        fi
    fi
    (
        unset KCONFIG_CONFIG
        if [ "$generated_source" = 1 ]; then
            if [ -s "${out}grub-tools/host-sdk.path" ]; then
                SDKROOT=$(cat "${out}grub-tools/host-sdk.path")
                export SDKROOT
            fi
            if [ "${GRUB_TARGET_TOOLCHAIN-gnu}" = gnu ] &&
               [ "$cross_set" != x ] &&
               [ -z "$cc_set$as_set$ld_set$objcopy_set$objdump_set$nm_set$strip_set$cpp_set" ]; then
                cross=$(cat "${out}grub-tools/firmware-cross-prefix.path")
                complete_prefix "$cross" || die "source handoff GCC toolchain is incomplete"
                set -- "$@" "CROSS_PREFIX=$cross"
            fi
            if [ "$hostcc_set" != x ]; then
                host_compiler=$(cat "${out}grub-tools/host-cc.path")
                test -x "$host_compiler" || die "source handoff host compiler is unavailable"
                set -- "$@" "HOSTCC=$host_compiler"
            fi
        fi
        MAKE="$make_tool" SEABIOS_AUTO_PULL=0 "$root/build.sh" grub-payload "$@" "OUT=$grub_out"
    )
    # Always package the matching VGA ROM from this build, even if a
    # reusable tools.env contains an older managed QEMU build path.
    if [ "$want_iso" = 1 ] && [ "$want_usb" = 1 ]; then
        set -- grub-media "$grub_config" "${grub_out}bios.bin.elf" "$iso" "$usb"
    elif [ "$want_usb" = 1 ]; then
        set -- grub-usb "$grub_config" "${grub_out}bios.bin.elf" "$usb"
    else
        set -- grub-iso "$grub_config" "${grub_out}bios.bin.elf" "$iso"
    fi
    SEABIOS_VGABIOS="${grub_out}vgabios.bin" SEABIOS_AUTO_PULL=0 \
        "$root/build.sh" "$@"
    if grep -qx 'CONFIG_GRUB_MEDIA_DESTINATION_PROMPT=y' "$selected_config"; then
        if [ -t 0 ] && [ -t 1 ]; then
            if [ "$want_iso" = 1 ]; then
                printf 'ISO destination: [f]ile (default), [d]isc? '
                IFS= read -r answer || answer=f
                case "$answer" in d|disc) SEABIOS_AUTO_PULL=0 "$root/build.sh" grub-burn-iso "$iso" ;; esac
            fi
            if [ "$want_usb" = 1 ]; then
                printf 'USB destination: [f]ile (default), [d]isk? '
                IFS= read -r answer || answer=f
                case "$answer" in d|disk) SEABIOS_AUTO_PULL=0 "$root/build.sh" grub-write-usb "$usb" ;; esac
            fi
        else
            printf '%s\n' 'SeaBIOS: noninteractive build; retaining image files only.'
        fi
    fi
    exit 0
fi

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

if [ "$mode" = grub-payload ]; then
    if [ "$(uname -s)" = Darwin ]; then
        SDKROOT=$(python3 "$root/scripts/resolve-host-sdk.py") || die "cannot resolve native macOS SDK"
        export SDKROOT
    fi
    mkdir -p "$out"
    config="$out.config"
    source_stamp="$out.config.source"
    # Never overwrite the ordinary source .config or other ROM products.
    # Keep a deliberately separate canonical firmware profile.
    if [ ! -f "$config" ] || ! cmp -s config.grub "$source_stamp"; then
        # Invalidate first: an interrupted olddefconfig must be retried,
        # even when an earlier source stamp matches the canonical profile.
        rm -f "$source_stamp"
        cp config.grub "$config"
        "$make_tool" "$@" "KCONFIG_CONFIG=$config" olddefconfig
        tmp_stamp=$(mktemp "$source_stamp.XXXXXX")
        trap 'rm -f "$tmp_stamp"' EXIT
        cp config.grub "$tmp_stamp"
        mv -f "$tmp_stamp" "$source_stamp"
        trap - EXIT
    fi
    exec "$make_tool" "$@" "KCONFIG_CONFIG=$config" all
fi

exec "$make_tool" "$@" all
