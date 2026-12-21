#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Test that the segmented-code %es check catches compiler block clears."""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
checker = root / "scripts/checksegstrings.py"

# Mirrors the floppy IRQ: a BDA store through %es, then a zeroed bregs.
source = r"""
struct regs { unsigned short ds, es; unsigned int r[6]; unsigned int code;
              unsigned short flags; };
extern void call(struct regs *r);
extern void *memset(void *s, int c, unsigned long n);
static inline void set_bda(unsigned char v)
{
    asm volatile("movw %%w0, %%%%es\n\tmovb %%1, %%%%es:0x3e" : : "r"(0x40), "q"(v));
}
void post_%(name)s(unsigned char type)
{
    set_bda(0x80);
    %(decl)s
    r.r[5] = 0x9100 | type;
    call(&r);
}
"""
variants = {
    "bad": "struct regs r = { };",
    "good": "struct regs r; memset(&r, 0, sizeof(r));",
}


def build(tmp, name):
    src = Path(tmp) / (name + ".c")
    obj = Path(tmp) / (name + ".s")
    src.write_text(source % {"name": name, "decl": variants[name]})
    subprocess.run(["cc", "-m16", "-Os", "-ffreestanding", "-fno-pic",
                    "-mregparm=3", "-mpreferred-stack-boundary=2",
                    "-minline-all-stringops", "-S", "-o", str(obj), str(src)],
                   check=True)
    return obj


def run(obj):
    return subprocess.run([sys.executable, str(checker), str(obj)],
                          capture_output=True, text=True)


with tempfile.TemporaryDirectory() as tmp:
    bad = run(build(tmp, "bad"))
    assert bad.returncode == 1, bad.stdout + bad.stderr
    assert "post_bad" in bad.stdout and "%es" in bad.stdout, bad.stdout
    good = run(build(tmp, "good"))
    assert good.returncode == 0, good.stdout + good.stderr
print("segmented %es string-operation checks passed")
