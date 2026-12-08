#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Compile actual far-pointer operands in both x86 segmented modes."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "src/farptr.h").read_text()
start = source.index("// Use scalar operands")
end = source.index("#define DECL_SEGFUNCS", start)
stub = r"""
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
union u64_u32_u { struct { u32 lo, hi; }; u64 val; };
extern u16 __segment_ES;
"""
probe = r"""
struct pair {u16 offset, seg;};
struct wide {u32 a,b;};
struct packed {u8 pad; struct pair addr; u64 sectors;} __attribute__((packed));
struct pair get_pair(struct packed *p) {return __GET_VAR("", ES, p->addr);}
void set_pair(struct packed *p, struct pair v) {__SET_VAR("", ES, p->addr, v);}
u64 get_wide(struct packed *p) {return __GET_VAR("", ES, p->sectors);}
void set_wide(struct packed *p, u64 v) {__SET_VAR("", ES, p->sectors, v);}
void set_constant(u8 *p) {__SET_VAR("", ES, *p, 7);}
u8 get_byte(const u8 *p) {return __GET_VAR("", ES, *p);}
u16 get_word(u16 *p) {return __GET_VAR("", ES, *p);}
u32 get_dword(u32 *p) {return __GET_VAR("", ES, *p);}
void set_word(u16 *p, u16 v) {__SET_VAR("", ES, *p, v);}
void set_dword(u32 *p, u32 v) {__SET_VAR("", ES, *p, v);}
void *get_ptr(void **p) {return __GET_VAR("", ES, *p);}
void set_ptr(void **p, void *v) {__SET_VAR("", ES, *p, v);}
struct wide get_struct8(struct wide *p) {return __GET_VAR("", ES, *p);}
void set_struct8(struct wide *p, struct wide v) {__SET_VAR("", ES, *p, v);}
"""
compilers = [os.environ["CC"]] if "CC" in os.environ else [
    cc for cc in ("gcc", "clang") if shutil.which(cc)]
if not compilers:
    raise SystemExit("An x86-capable GCC or Clang is required")
count = 0
with tempfile.TemporaryDirectory(prefix="seabios-farptr-") as tmp:
    c = Path(tmp) / "probe.c"
    obj = Path(tmp) / "probe.o"
    c.write_text(stub + source[start:end] + probe)
    for cc in compilers:
        for mode in ("-m16", "-m32"):
            for opt in ("-O0", "-Os", "-O2"):
                subprocess.run([cc, mode, opt, "-ffreestanding",
                                "-fno-pic", "-fno-pie", "-Wall", "-Wextra",
                                "-Werror", "-c", str(c), "-o", str(obj)],
                               check=True)
                count += 1
print(f"SeaBIOS far-pointer operands: {count} compile cases passed")
