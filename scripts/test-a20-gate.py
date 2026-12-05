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
static int legacy, cpu_gate, fast_stuck, writes, reset_bit;
#define PORT_A20 0x92
#define A20_ENABLE_BIT 2
#define A20_RESET_BIT 1
#define barrier() __asm__ __volatile__("" : : : "memory")
static u16 low_word, high_word;
static u16 *alias(unsigned seg)
{
    return seg && (legacy ? cpu_gate : fast || keyboard) ? &high_word : &low_word;
}
#define GET_FARVAR(seg, var) (*(alias(seg)))
#define SET_FARVAR(seg, var, val) (*(alias(seg)) = (val))
static u8 get_a20(void) { return fast; }
static u8 inb(unsigned port)
{
    assert(port == PORT_A20);
    return (fast ? 2 : 0) | reset_bit;
}
static void outb(u8 value, unsigned port)
{
    assert(port == PORT_A20 && !(value & A20_RESET_BIT));
    writes++;
    if (!fast_stuck) {
        fast = !!(value & A20_ENABLE_BIT);
        cpu_gate = fast;
    }
}
static void set_a20(int enabled)
{
    if (fast != enabled)
        outb(enabled ? A20_ENABLE_BIT : 0, PORT_A20);
}
static u32 save_flags(void) { return irq; }
static void irq_disable(void) { irq = 0; }
static void restore_flags(u32 flags) { irq = flags; }
static void i8042_disable_a20(void)
{
    disables++;
    if (!stuck) {
        keyboard = 0;
        cpu_gate = 0;
    }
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

    // Legacy CPU gate was disabled by the keyboard controller while
    // port 92 still reported enabled. A BIOS enable must actually write.
    legacy = 1;
    fast = 1; keyboard = cpu_gate = 0; writes = 0; reset_bit = 1;
    low_word = 0x1357; high_word = 0x2468;
    handle_152401(&r);
    assert(!r.cf && cpu_gate && fast && writes == 1);
    assert(low_word == 0x1357 && high_word == 0x2468);

    // An already enabled gate needs no redundant write.
    handle_152401(&r);
    assert(!r.cf && writes == 1);

    // Failed reassertion must not falsely report success.
    cpu_gate = 0; fast_stuck = 1; writes = 0;
    handle_152401(&r);
    assert(r.cf && r.ah == RET_EUNSUPPORTED && writes == 1);
    assert(low_word == 0x1357 && high_word == 0x2468);

    // Exercise temporary moves with both latches in every combined
    // state; an existing owner must never be disturbed.
    legacy = stuck = fast_stuck = reset_bit = 0;
    u8 saved_fast, saved_enabled;
    for (int f = 0; f < 2; f++)
        for (int k = 0; k < 2; k++) {
            fast = f; keyboard = k; writes = disables = 0;
            assert(bios_a20_move_begin(&saved_fast, &saved_enabled));
            assert(saved_fast == f && saved_enabled == (f || k));
            assert(bios_a20_enabled());
            assert(bios_a20_move_end(saved_fast, saved_enabled));
            assert(fast == f && keyboard == k);
            assert(bios_a20_enabled() == (f || k));
            assert(writes == (f || k ? 0 : 2) && !disables);
        }

    // Legacy stale-high fast latch: restore the effective disabled state.
    legacy = 1; fast = 1; keyboard = cpu_gate = 0; writes = disables = 0;
    assert(bios_a20_move_begin(&saved_fast, &saved_enabled));
    assert(saved_fast && !saved_enabled && cpu_gate);
    assert(bios_a20_move_end(saved_fast, saved_enabled));
    assert(fast && !cpu_gate && !keyboard && disables == 1);

    // Failed activation is detected before the caller can copy memory.
    fast = cpu_gate = 0; fast_stuck = 1;
    assert(!bios_a20_move_begin(&saved_fast, &saved_enabled));
    assert(bios_a20_move_end(saved_fast, saved_enabled));

    // If restoration fails, the move must report an A20 error.
    fast_stuck = 0;
    assert(bios_a20_move_begin(&saved_fast, &saved_enabled));
    fast_stuck = 1;
    assert(!bios_a20_move_end(saved_fast, saved_enabled));
    assert(low_word == 0x1357 && high_word == 0x2468);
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
print("A20 gate: 288 combinations, stuck controller, 3 stale-latch and 7 temporary-move checks passed")
