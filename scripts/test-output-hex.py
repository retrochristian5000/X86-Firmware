#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Verify firmware hexadecimal formatting against independent expected text."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/output.c").read_text()
body = source[source.index("// Output a single digit hex character."):
              source.index("static inline int\nisdigit(")]
stub = r"""
#include <assert.h>
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
struct putcinfo { char buf[32]; unsigned used; };
struct pci_device { unsigned bdf; };
static unsigned pci_bdf_to_bus(unsigned bdf) { return bdf >> 8; }
static unsigned pci_bdf_to_dev(unsigned bdf) { return (bdf >> 3) & 31; }
static unsigned pci_bdf_to_fn(unsigned bdf) { return bdf & 7; }
static void emit_char(struct putcinfo *action, char c)
{
    assert(action->used < sizeof(action->buf) - 1);
    action->buf[action->used++] = c;
    action->buf[action->used] = 0;
}
#undef putc
#define putc emit_char
"""
checks = r"""
static void test_hex(u32 value, int width, int uppercase)
{
    char expected[32];
    int w = (width < 1 || width > 8) ? 8 : width;
    u32 mask = w == 8 ? UINT32_MAX : (UINT32_C(1) << (4 * w)) - 1;
    struct putcinfo out = {0};
    snprintf(expected, sizeof(expected), uppercase ? "%0*X" : "%0*x",
             w, value & mask);
    puthex(&out, value, width, uppercase);
    assert(!strcmp(out.buf, expected));
}
static void test_pretty(u32 value, int width, char padchar, int uppercase)
{
    char expected[32];
    struct putcinfo out = {0};
    const char *fmt = uppercase ? (padchar == '0' ? "%0*X" : "%*X")
                                : (padchar == '0' ? "%0*x" : "%*x");
    snprintf(expected, sizeof(expected), fmt, width, value);
    putprettyhex(&out, value, width, padchar, uppercase);
    assert(!strcmp(out.buf, expected));
}
int main(void)
{
    static const u32 samples[] = {0, 1, 0x10, 0xf0, 0xffffff,
        0x1000000, 0x80000000, 0xdeadbeef, UINT32_MAX};
    for (int uppercase = 0; uppercase < 2; uppercase++) {
        for (u32 n = 0; n < 65536; n++) {
            for (int w = 1; w <= 8; w++)
                test_hex((n << 16) | (65535 - n), w, uppercase);
        }
        for (unsigned n = 0; n < sizeof(samples)/sizeof(samples[0]); n++) {
            for (int w = -2; w <= 16; w++) {
                test_hex(samples[n], w, uppercase);
                if (w >= 0) {
                    test_pretty(samples[n], w, '0', uppercase);
                    test_pretty(samples[n], w, ' ', uppercase);
                }
            }
            test_hex(samples[n], INT_MIN, uppercase);
            test_hex(samples[n], INT_MAX, uppercase);
        }
    }
    for (unsigned bdf = 0; bdf < 65536; bdf++) {
        struct pci_device device = {.bdf = bdf};
        struct putcinfo out = {0};
        char expected[32];
        snprintf(expected, sizeof(expected), "%02x:%02x.%x",
                bdf >> 8, (bdf >> 3) & 31, bdf & 7);
        put_pci_device(&out, &device);
        assert(!strcmp(out.buf, expected));
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-output-hex-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("Firmware hex formatting: 1,115,102 exact-output cases passed")
