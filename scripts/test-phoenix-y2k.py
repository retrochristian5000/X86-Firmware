#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the production RTC date handlers with deterministic CMOS."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/clock.c").read_text()
snapshot = src[src.index("static int\nrtc_read_triplet("):
               src.index("\nvoid\nclock_setup(")]
handlers = src[src.index("static void\nhandle_1a04("):
               src.index("// Set Alarm Time in CMOS")]
rtc = (root / "src/hw/rtc.h").read_text()
regs = "\n".join(line for line in rtc.splitlines()
                 if line.startswith(("#define CMOS_", "#define RTC_")))
program = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint32_t u32;
#define GET_LOW(x) (x)
#define SET_LOW(x, v) ((x) = (v))
struct bregs { u8 ah, al, ch, cl, dh, dl, cf; };
static u8 Century, cmos[128];
static unsigned writes, busy;
static void set_invalid(struct bregs *r) { r->cf = 1; }
static void set_success(struct bregs *r) { r->cf = 0; }
static int rtc_updating(void) { return busy; }
static u8 rtc_read(u8 i) { return cmos[i]; }
static void rtc_write(u8 i, u8 v) { writes++; cmos[i] = v; }
""" + regs + "\n" + (root / "src/rtc-date.h").read_text() + snapshot + handlers + r"""
static void check(unsigned c, unsigned y, unsigned m, unsigned d,
                  int valid, int binary)
{
    struct bregs r = { .ah=5, .ch=c, .cl=y, .dh=m, .dl=d, .cf=1 };
    memset(cmos, 0, sizeof(cmos));
    cmos[CMOS_STATUS_B] = RTC_B_24HR | RTC_B_AIE |
                        (binary ? RTC_B_BIN : 0);
    u8 old[128];
    memcpy(old, cmos, sizeof(old));
    writes = 0;
    handle_1a05(&r);
    assert(r.cf == !valid);
    if (!valid) {
        assert(!writes && !memcmp(old, cmos, sizeof(old)));
        return;
    }
    assert(writes == (CONFIG_QEMU ? 6u : 5u));
    assert(cmos[CMOS_STATUS_B] == old[CMOS_STATUS_B]);
    assert(cmos[CMOS_RTC_YEAR] ==
           (binary ? rtc_date_bcd_decode(y) : (int)y));
    if (CONFIG_QEMU)
        assert(cmos[CMOS_CENTURY] ==
               (binary ? rtc_date_bcd_decode(c) : (int)c));
    writes = 0;
    r = (struct bregs){ .ah=4, .cf=1 };
    handle_1a04(&r);
    assert(!r.cf && !writes);
    assert(r.ch == c && r.cl == y && r.dh == m && r.dl == d);
}
int main(void)
{
    for (int binary = 0; binary < 2; binary++) {
        check(0x19, 0x99, 0x12, 0x31, 1, binary);
        check(0x20, 0x00, 0x01, 0x01, 1, binary);
        check(0x20, 0x00, 0x02, 0x29, 1, binary);
        check(0x19, 0x00, 0x02, 0x29, 0, binary);
        check(0x21, 0x00, 0x02, 0x29, 0, binary);
        check(0x24, 0x00, 0x02, 0x29, 1, binary);
        check(0x20, 0x01, 0x02, 0x29, 0, binary);
        check(0x20, 0x00, 0x04, 0x31, 0, binary);
        check(0x20, 0x00, 0x08, 0x31, 1, binary);
        check(0x20, 0x00, 0x13, 0x01, 0, binary);
        check(0x20, 0x00, 0x02, 0x00, 0, binary);
        check(0x20, 0x9a, 0x01, 0x01, 0, binary);
        check(0x19, 0x00, 0x01, 0x01, 1, binary);
        check(0x00, 0x00, 0x01, 0x01, 0, binary);
    }
    check(0x20, 0x00, 0x02, 0x29, 1, 1);
    cmos[CMOS_RTC_MONTH] = 13;
    struct bregs r = { .ah=4, .ch=0xab, .cl=0xcd, .dh=0xef, .dl=0xff };
    handle_1a04(&r);
    assert(r.cf && r.ch == 0xab && r.cl == 0xcd && r.dh == 0xef && r.dl == 0xff);
    busy = 1;
    writes = 0;
    r = (struct bregs){ .ah=5, .ch=0x20, .cl=0, .dh=1, .dl=1 };
    handle_1a05(&r);
    assert(r.cf && !writes);
    handle_1a04(&r);
    assert(r.cf && !writes);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-y2k-") as tmp:
    source = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    source.write_text(program)
    for config in (0, 1):
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                        f"-DCONFIG_QEMU={config}", str(source), "-o", str(exe)],
                       check=True)
        subprocess.run([str(exe)], check=True)
print("Phoenix-compatible RTC date handler tests passed")
