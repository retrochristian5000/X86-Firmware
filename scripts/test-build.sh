#!/bin/sh
# Script to test if the build works properly.

mkdir -p "${OUT}" || { echo -1; exit 0; }
TMPDIR_BUILD=$(mktemp -d "${OUT}/tmp_testbuild.XXXXXX") || { echo -1; exit 0; }
trap 'rm -rf "$TMPDIR_BUILD"' 0
trap 'exit 1' HUP INT TERM
: "${OBJCOPY:=objcopy}"
: "${PYTHON:=python3}"
# Keep every compiler probe on the actual 32-bit firmware ABI.
: "${TEST_CFLAGS:=-m32 -march=i386 -ffreestanding -fno-pie -fno-stack-protector}"
TMPFILE1=${TMPDIR_BUILD}/tmp_testcompile1.c
TMPFILE1o=${TMPDIR_BUILD}/tmp_testcompile1.o
TMPFILE1_ld=${TMPDIR_BUILD}/tmp_testcompile1.lds
TMPFILE2=${TMPDIR_BUILD}/tmp_testcompile2.c
TMPFILE2o=${TMPDIR_BUILD}/tmp_testcompile2.o
TMPFILE3o=${TMPDIR_BUILD}/tmp_testcompile3.o

# Test if ld's alignment handling is correct.  This is a known problem
# with the linker that ships with Ubuntu 11.04.
cat - > "$TMPFILE1" <<EOF
const char v1[] __attribute__((section(".text.v1"))) = "0123456789";
const char v2[] __attribute__((section(".text.v2"))) = "0123456789";
EOF
cat - > "$TMPFILE1_ld" <<EOF
SECTIONS
{
     .mysection 0x88f0 : {
. = ABSOLUTE(0x8900) ;
*(.text.v1)
. = ABSOLUTE(0x8910) ;
*(.text.v2)
. = ABSOLUTE(0x8920) ;
     }
}
ASSERT(ADDR(.mysection) == 0x88f0, "wrong output address")
ASSERT(SIZEOF(.mysection) == 0x30, "wrong output size")
ASSERT(v1 == 0x8900 && v2 == 0x8910, "wrong input section placement")
EOF
$CC $TEST_CFLAGS -c "$TMPFILE1" -o "$TMPFILE1o" > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "Unable to execute the C compiler ($CC)." >&2
    echo "" >&2
    echo "Please install a working compiler and retry." >&2
    echo -1
    exit 0
fi
$LD -m elf_i386 -T "$TMPFILE1_ld" "$TMPFILE1o" -o "$TMPFILE2o" > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "The version of LD on this system ($LD) does not properly handle" >&2
    echo "alignments.  As a result, this project can not be built." >&2
    echo "" >&2
    echo "The problem may be the result of this LD bug report:" >&2
    echo " http://sourceware.org/bugzilla/show_bug.cgi?id=12726" >&2
    echo "" >&2
    echo "Please update to a working version of binutils and retry." >&2
    echo -1
    exit 0
fi

# A successful link alone does not prove that the layout is correct.
# Ignore padding bytes, which can differ between ELF linkers.
if ! $OBJCOPY -O binary -j .mysection "$TMPFILE2o" "$TMPDIR_BUILD/layout.bin" ||
   ! $PYTHON - "$TMPDIR_BUILD/layout.bin" <<'PY'
import pathlib
import sys
data = pathlib.Path(sys.argv[1]).read_bytes()
expected = b'0123456789\0'
sys.exit(0 if len(data) == 0x30
         and data[0x10:0x1b] == expected
         and data[0x20:0x2b] == expected else 1)
PY
then
    echo "Linker ($LD) produced incorrect firmware section placement." >&2
    echo -1
    exit 0
fi

# Test for "-fwhole-program".  Older versions of gcc (pre v4.1) don't
# support the whole-program optimization - detect that.
$CC $TEST_CFLAGS -Werror -fwhole-program -S -o /dev/null -xc /dev/null > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "  Working around no -fwhole-program" >&2
    echo 2
    exit 0
fi

# Test if "visible" variables and functions are marked global.  On
# OpenSuse 10.3 "visible" variables declared with "extern" first
# aren't marked as global in the resulting assembler.  On Ubuntu 7.10
# "visible" functions aren't marked as global in the resulting
# assembler.
cat - > "$TMPFILE1" <<EOF
void __attribute__((externally_visible)) t1(void) { }
extern unsigned char v1;
unsigned char v1 __attribute__((section(".data16.foo.19"))) __attribute__((externally_visible));
EOF
cat - > "$TMPFILE2" <<EOF
void t1(void);
extern unsigned char v1;
int __attribute__((externally_visible)) probe_entry(void) { t1(); return v1; }
EOF
# Link only freestanding ELF32 objects. The GCC driver may otherwise choose
# the host's default PIE, startup files or dynamic linker in this probe.
if ! $CC $TEST_CFLAGS -Werror -c -fwhole-program "$TMPFILE1" -o "$TMPFILE1o" > /dev/null 2>&1 ||
   ! $CC $TEST_CFLAGS -Werror -c -fwhole-program "$TMPFILE2" -o "$TMPFILE2o" > /dev/null 2>&1 ||
   ! $LD -m elf_i386 -e probe_entry "$TMPFILE1o" "$TMPFILE2o" -o "$TMPFILE3o" > /dev/null 2>&1; then
    echo "  Working around non-functional -fwhole-program" >&2
    echo 2
    exit 0
fi

echo 0

# Also, the Ubuntu 8.04 compiler has a bug causing corruption when the
# "ebp" register is clobberred in an "asm" statement.  The code has
# been modified to not clobber "ebp" - no test is available yet.

