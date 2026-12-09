#!/bin/sh
# Validate the direct GAS path used by the VGA assembly fixup.
set -eu
: "${AS:=as}"
: "${OBJCOPY:=objcopy}"
tmp=$(mktemp -d "${TMPDIR:-/tmp}/seabios-gas.XXXXXX")
trap 'rm -rf "$tmp"' 0
trap 'exit 1' HUP INT TERM
cat > "$tmp/probe.s" <<'EOF'
.text
push %eax
movl 4(%esp), %eax
ret
.code16
ljmp $0xf000, $0x1234
.code32
ret
EOF
if ! $AS --32 --fatal-warnings src/code16gcc.s "$tmp/probe.s" -o "$tmp/probe.o" ||
   ! $OBJCOPY -O binary -j .text "$tmp/probe.o" "$tmp/probe.bin"; then
    echo "Error: AS/OBJCOPY cannot produce SeaBIOS i386 firmware code." >&2
    exit 1
fi
bytes=$(od -An -v -tx1 "$tmp/probe.bin")
bytes=$(printf '%s' "$bytes" | tr -d '[:space:]')
if [ "$bytes" != 665067668b44240466c3ea341200f0c3 ]; then
    echo "Error: AS emitted unexpected SeaBIOS mixed-mode instruction bytes." >&2
    exit 1
fi
