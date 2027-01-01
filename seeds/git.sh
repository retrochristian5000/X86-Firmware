#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Standalone root capability: never install or build Git to fetch Git.
set -eu
marker=whp-seabios-git-seed-adapter
case "${1-}" in
    --whp-git-adapter-probe) printf '%s\n' "$marker"; exit 0 ;;
esac

try_git() (
    case "$1" in
        */*) candidate=$1 ;;
        ''|*[[:space:]]*) exit 1 ;;
        *) candidate=$(command -v "$1" 2>/dev/null) || exit 1 ;;
    esac
    [ -f "$candidate" ] && [ -x "$candidate" ] || exit 1
    case "$candidate" in
        *'
'*|*"$(printf '\r')"*) exit 1 ;;
        /*) ;;
        */*) candidate=$(CDPATH= cd -P -- "${candidate%/*}" && pwd -P)/${candidate##*/} ;;
        *) candidate=$(pwd -P)/$candidate ;;
    esac
    if identity=$("$candidate" --whp-git-adapter-probe 2>/dev/null); then
        case "$identity" in whp-*-git-seed-adapter) exit 1 ;; esac
    else
        status=$?
        # Git uses exit 129 for an unknown option; other signal-like
        # failures must not be hidden by provider fallback.
        [ "$status" -le 129 ] || exit "$status"
    fi
    banner=$("$candidate" --version 2>/dev/null) || exit "$?"
    case "$banner" in 'git version '*) ;; *) exit 1 ;; esac

    # Probe an actual local fetch and exact object lookup. No network,
    # user repository, user config, signing keys or template hooks.
    unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE
    unset GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
    export GIT_ALLOW_PROTOCOL=file LC_ALL=C
    scratch=$(mktemp -d "${TMPDIR:-/tmp}/seabios-git-seed.XXXXXX") || exit 1
    trap 'rm -rf -- "$scratch"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    "$candidate" init -q --template= "$scratch/origin" >/dev/null 2>&1 || exit "$?"
    "$candidate" -C "$scratch/origin" -c user.name=Seed -c user.email=seed@example.invalid \
        -c commit.gpgsign=false commit -qm seed --allow-empty >/dev/null 2>&1 || exit "$?"
    pin=$("$candidate" -C "$scratch/origin" rev-parse --verify HEAD) || exit "$?"
    case "$pin" in ''|*[!0-9a-f]*) exit 1 ;; esac
    [ "${#pin}" -eq 40 ] || [ "${#pin}" -eq 64 ] || exit 1
    "$candidate" init -q --template= "$scratch/checkout" >/dev/null 2>&1 || exit "$?"
    "$candidate" -C "$scratch/checkout" fetch -q --no-tags --no-recurse-submodules "$scratch/origin" "$pin" >/dev/null 2>&1 || exit "$?"
    "$candidate" -C "$scratch/checkout" cat-file -e "$pin^{commit}" || exit "$?"
    "$candidate" -C "$scratch/checkout" checkout -q --detach "$pin" >/dev/null 2>&1 || exit "$?"
    [ "$("$candidate" -C "$scratch/checkout" rev-parse --verify HEAD)" = "$pin" ] || exit 1
    "$candidate" -C "$scratch/checkout" rev-parse --show-superproject-working-tree >/dev/null || exit "$?"
    "$candidate" -C "$scratch/checkout" submodule status >/dev/null || exit "$?"
    printf '%s\n' "$candidate"
)

search_path() (
    remaining=${PATH-}
    while :; do
        case "$remaining" in
            *:*) directory=${remaining%%:*}; remaining=${remaining#*:}; more=1 ;;
            *) directory=$remaining; more=0 ;;
        esac
        [ -n "$directory" ] || directory=.
        case "$1:$directory" in
            non-system:/usr/bin|non-system:/bin) ;;
            *)
                if try_git "$directory/git"; then exit 0; else
                    status=$?
                    [ "$status" -lt 129 ] || exit "$status"
                fi ;;
        esac
        [ "$more" = 1 ] || break
    done
    exit 1
)

select_git() {
    if [ "${SEABIOS_GIT_SEED+x}" = x ]; then
        requested=$SEABIOS_GIT_SEED
    elif [ "${GIT+x}" = x ]; then
        requested=$GIT
    elif [ "${WHP_GIT_SEED+x}" = x ]; then
        requested=$WHP_GIT_SEED
    else
        requested=
        if [ "$(uname -s)" = Darwin ]; then
            if search_path non-system; then return; else
                status=$?; [ "$status" -lt 129 ] || return "$status"
            fi
            # Homebrew may be installed but missing from PATH.
            for prefix in "${HOMEBREW_PREFIX-}" /opt/homebrew /usr/local; do
                [ -n "$prefix" ] || continue
                for candidate in "$prefix/bin/git" "$prefix/opt/git/bin/git"; do
                    if try_git "$candidate"; then return; else
                        status=$?; [ "$status" -lt 129 ] || return "$status"
                    fi
                done
            done
        fi
        if search_path all; then return; else
            status=$?; [ "$status" -lt 129 ] || return "$status"
        fi
        printf '%s\n' 'SeaBIOS: no usable Git seed; install Git or set SEABIOS_GIT_SEED.' >&2
        return 1
    fi
    if try_git "$requested"; then return; else
        status=$?
        [ "$status" -lt 129 ] || return "$status"
    fi
    printf 'SeaBIOS: explicit Git seed is unusable: %s\n' "$requested" >&2
    return 1
}

seed=$(select_git) || exit "$?"
case "${1-}" in
    --print-seed) printf '%s\n' "$seed" ;;
    --check) printf 'SeaBIOS Git seed: %s\n' "$seed"; "$seed" --version ;;
    *) exec "$seed" "$@" ;;
esac
