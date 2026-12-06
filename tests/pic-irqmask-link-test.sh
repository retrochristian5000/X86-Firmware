#!/bin/sh
# SPDX-License-Identifier: LGPL-3.0-or-later
# Link the PIC reader without hw/pic.c in each firmware execution mode.
# Run with an x86 ELF compiler and linker (CC and LD may be overridden).
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM

cat > "$tmp/probe.c" <<'EOF'
#include "hw/pic.h"
u16 probe(void)
{
    return pic_irqmask_read();
}
EOF

for enabled in 0 1; do
    printf '#define CONFIG_HARDWARE_IRQ %s\n' "$enabled" > "$tmp/autoconf.h"
    for mode in 16 32seg 32flat; do
        case "$mode" in
            16) flags="-m16 -DMODE16=1 -DMODESEGMENT=1" ;;
            32seg) flags="-m32 -DMODE16=0 -DMODESEGMENT=1" ;;
            32flat) flags="-m32 -DMODE16=0 -DMODESEGMENT=0" ;;
        esac
        # Intentional word splitting of compiler command and mode flags.
        ${CC:-gcc} $flags -Os -ffreestanding -fno-pic -fno-pie \
            -fno-stack-protector -I"$tmp" -I"$root/src" \
            -c "$tmp/probe.c" -o "$tmp/probe.o"
        ${LD:-ld} -m elf_i386 -e probe "$tmp/probe.o" -o "$tmp/probe.elf"
    done
done
echo "PIC mask reader links in all six mode/configuration combinations"
