#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual SMBIOS record walker against bounded input."""

import os
from pathlib import Path
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/fw/biostables.c").read_text(encoding="utf-8")
header = (ROOT / "src/std/smbios.h").read_text(encoding="utf-8")
begin = header.index("struct smbios_structure_header {")
end = header.index("} PACKED;", begin) + len("} PACKED;")
record_header = header[begin:end]
begin = source.index("static u32\nsmbios_record_size(")
end = source.index("\nvoid *\nsmbios_21_next(", begin)
walker = source[begin:end]

program = """
#include <assert.h>
#include <stddef.h>
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define PACKED __attribute__((packed))
""" + record_header + "\n" + walker + r"""
int main(void)
{
    u8 good[] = {0,4,0,0,0,0, 1,4,1,0,'A',0,0,
                 127,4,2,0,0,0, 2,4,3,0,0,0};
    u8 small[] = {1,3,0,0,0,0};
    u8 zero[] = {1,0,0,0,0,0};
    u8 truncated[] = {1,9,0,0,0,0};
    u8 missing[] = {1,4,0,0,'A',0};
    u8 formatted[] = {1,6,0,0,0,0,'B',0,0};
    u8 no_strings[] = {1,4,0,0,0,0};
    assert(smbios_next(good, sizeof(good), NULL) == good);
    assert(smbios_next(good, sizeof(good), good) == good + 6);
    assert(smbios_next(good, sizeof(good), good + 6) == good + 13);
    assert(!smbios_next(good, sizeof(good), good + 13));
    assert(!smbios_next(good, sizeof(good), good + sizeof(good)));
    assert(!smbios_next(NULL, 0, NULL));
    assert(!smbios_next(small, sizeof(small), NULL));
    assert(!smbios_next(zero, sizeof(zero), NULL));
    assert(!smbios_next(truncated, sizeof(truncated), NULL));
    assert(!smbios_next(missing, sizeof(missing), NULL));
    assert(smbios_record_size(formatted, sizeof(formatted)) == sizeof(formatted));
    assert(!smbios_record_size(formatted, sizeof(formatted) - 1));
    assert(smbios_next(no_strings, sizeof(no_strings), NULL) == no_strings);
    assert(!smbios_next(no_strings, sizeof(no_strings), no_strings));
    for (u32 i = 0; i < sizeof(no_strings); i++)
        assert(!smbios_next(no_strings, i, NULL));
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-smbios-") as tmp:
    unit = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    unit.write_text(program, encoding="utf-8")
    subprocess.run(
        [*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Wall",
         "-Wextra", "-Werror", str(unit), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("SMBIOS bounded record traversal: verified")
