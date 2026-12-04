#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Mock both A20 sources and exercise the actual BIOS handlers."""
from pathlib import Path
import shutil
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/system.c").read_text()
body = src[src.index("static u8\nbios_a20_enabled"):
           src.index("static void\nhandle_152403")]
stub = r"""
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
#define CONFIG_QEMU 1
#define RET_EUNSUPPORTED 0x86
struct bregs { u8 ah, al; int cf; };
static int fast, keyboard, stuck, disables, irq = 1;
static u16 low_word, high_word;
static u16 *alias(unsigned seg)
{
    return seg && (fast || keyboard) ? &high_word : &low_word;
}
#define GET_FARVAR(seg, var) (*(alias(seg)))
#define SET_FARVAR(seg, var, val) (*(alias(seg)) = (val))
static u8 get_a20(void) { return fast; }
static void set_a20(int enabled) { fast = enabled; }
static u32 save_flags(void) { return irq; }
static void irq_disable(void) { irq = 0; }
static void restore_flags(u32 flags) { irq = flags; }
static void i8042_disable_a20(void)
{
    disables++;
    if (!stuck)
        keyboard = 0;
}
static void set_code_success(struct bregs *r) { r->ah = r->cf = 0; }
static void set_code_invalid_silent(struct bregs *r, u8 code)
{
    r->ah = code;
    r->cf = 1;
}
"""
# The firmware's segmented macros consume their lvalue address. In the
# host mock, explicitly consume it too, without dereferencing that address.
stub = stub.replace("(*(alias(seg)))",
                    "((void)&(var), *(alias(seg)))")
stub = stub.replace("(*(alias(seg)) = (val))",
                    "((void)&(var), *(alias(seg)) = (val))")
checks = r"""
int main(void)
{
    const u16 values[] = {0, 1, 0x1234, 0xffff, 0xaaaa, 0x5555};
    for (int f = 0; f < 2; f++)
        for (int k = 0; k < 2; k++)
            for (unsigned l = 0; l < sizeof(values)/sizeof(*values); l++)
                for (unsigned h = 0; h < sizeof(values)/sizeof(*values); h++)
                    for (int enabled = 0; enabled < 2; enabled++) {
                        struct bregs r = {0};
                        fast = f; keyboard = k; irq = enabled; disables = 0;
                        low_word = values[l]; high_word = values[h];
                        handle_152402(&r);
                        assert(!r.cf && r.al == (f || k));
                        assert(low_word == values[l] && high_word == values[h]);
                        assert(irq == enabled);
                        handle_152400(&r);
                        assert(!r.cf && !fast && !keyboard && disables == k);
                        handle_152402(&r);
                        assert(!r.al);
                        handle_152401(&r);
                        assert(!r.cf && fast);
                        handle_152402(&r);
                        assert(r.al == 1);
                        assert(low_word == values[l] && high_word == values[h]);
                        assert(irq == enabled);
                    }
    struct bregs r = {0};
    stuck = keyboard = 1;
    handle_152400(&r);
    assert(r.cf && r.ah == RET_EUNSUPPORTED);
    return 0;
}
"""
cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
if not cc:
    raise SystemExit("native C compiler required")
with tempfile.TemporaryDirectory(prefix="seabios-a20-gate-") as tmp:
    source = Path(tmp) / "test.c"
    binary = Path(tmp) / "test"
    source.write_text(stub + body + checks)
    subprocess.run([cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    str(source), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("A20 gate: 288 combinations and stuck-controller check passed")
