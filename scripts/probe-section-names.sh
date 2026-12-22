#!/bin/sh
# Probe the assembler used for firmware objects, not its version string.
set -eu
mode=$1
shift
: "${CC:=gcc}" "${AS:=as}" "${OBJDUMP:=objdump}"
tmp=$(mktemp -d "${TMPDIR:-/tmp}/seabios-sections.XXXXXX")
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM

case "$mode" in
    cc)
        cat > "$tmp/probe.c" <<'SRC'
unsigned char a __attribute__((section(".data.seabios/first"))) = 1;
unsigned char b __attribute__((section(".data.seabios/second"))) = 2;
SRC
        ;;
    as)
        cat > "$tmp/probe.s" <<'SRC'
.section .data.seabios/first,"aw"
.byte 1
.section .data.seabios/second,"aw"
.byte 2
SRC
        ;;
    *) exit 1 ;;
esac

probe() {
    option=$1
    shift
    case "$mode" in
        cc) $CC "$@" ${option:+"$option"} -ffreestanding -Werror \
                -c "$tmp/probe.c" -o "$tmp/probe.o" ;;
        as) $AS "$@" ${option:+"$option"} --fatal-warnings \
                "$tmp/probe.s" -o "$tmp/probe.o" ;;
    esac > /dev/null 2>&1 || return 1
    $OBJDUMP -h "$tmp/probe.o" > "$tmp/sections" 2>/dev/null || return 1
    awk '$2 == ".data.seabios/first" { first = 1 }
         $2 == ".data.seabios/second" { second = 1 }
         END { exit !(first && second) }' "$tmp/sections"
}

if probe '' "$@"; then
    printf '%s\n' none
else
    case "$mode" in
        cc) option=-Wa,--divide ;;
        as) option=--divide ;;
    esac
    probe "$option" "$@"
    printf '%s\n' "$option"
fi
