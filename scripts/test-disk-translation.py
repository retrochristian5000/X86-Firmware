#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the actual SeaBIOS disk geometry translation functions."""
from pathlib import Path
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / "src/block.c").read_text()
body = src[src.index("static int\nhost_lchs_supplied("):
           src.index(" * Drive mapping")].rsplit("/***", 1)[0]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
#define CONFIG_QEMU 1
#define DTYPE_ATA 1
#define CMOS_BIOS_DISKTRANSFLAG 0x39
#define TRANSLATION_NONE 0
#define TRANSLATION_LBA 1
#define TRANSLATION_LARGE 2
#define TRANSLATION_RECHS 3
#define TRANSLATION_HOST 4
struct chs_s { u16 cylinder, head, sector; };
struct drive_s {
    struct chs_s lchs, pchs;
    u64 sectors;
    u8 type, cntl_id, translation;
};
static u8 cmos;
static u8 rtc_read(unsigned reg)
{
    assert(reg == CMOS_BIOS_DISKTRANSFLAG);
    return cmos;
}
static void mock_debug(int level, const char *format, ...)
{
    (void)level;
    (void)format;
}
#define dprintf mock_debug
"""
checks = r"""
static void check(u64 capacity, struct chs_s pchs, struct chs_s host,
                  u8 type, u8 policy, u8 expected_policy,
                  u16 cylinders, u16 heads, u16 spt)
{
    struct drive_s d = {.pchs = pchs, .lchs = host, .sectors = capacity,
                        .type = type, .cntl_id = 1};
    cmos = policy << 2;
    setup_translation(&d);
    assert(d.translation == expected_policy);
    assert(d.lchs.cylinder == cylinders && d.lchs.head == heads
           && d.lchs.sector == spt);
    if (capacity && expected_policy == TRANSLATION_LBA) {
        assert(cylinders && heads && spt);
        assert((u64)cylinders * heads * spt <= capacity);
    }
}
int main(void)
{
    const struct chs_s empty = {0}, normal = {1024, 16, 63};
    const u64 tiny[] = {1, 62, 63, 64, 126, 1007, 1008, 1009};
    const u16 heads[] = {1, 1, 1, 1, 2, 15, 16, 16};
    const u16 spt[] = {1, 62, 63, 63, 63, 63, 63, 63};
    for (unsigned i = 0; i < sizeof(tiny)/sizeof(*tiny); i++)
        check(tiny[i], empty, empty, DTYPE_ATA, TRANSLATION_LBA,
              TRANSLATION_LBA, 1, heads[i], spt[i]);
    check(0, empty, empty, DTYPE_ATA, TRANSLATION_LBA,
          TRANSLATION_LBA, 0, 16, 63);
    const u64 large[] = {16450560ULL, 976562500ULL, 1953125000ULL,
                         5860000000ULL};
    for (unsigned i = 0; i < sizeof(large)/sizeof(*large); i++)
        check(large[i], normal, empty, DTYPE_ATA, TRANSLATION_LBA,
              TRANSLATION_LBA, 1024, 255, 63);
    check(1032192, normal, empty, DTYPE_ATA, TRANSLATION_NONE,
          TRANSLATION_NONE, 1024, 16, 63);
    check(2064384, (struct chs_s){2048, 16, 63}, empty,
          DTYPE_ATA, TRANSLATION_LARGE, TRANSLATION_LARGE, 1024, 32, 63);
    check(2064384, (struct chs_s){2048, 16, 63}, empty,
          DTYPE_ATA, TRANSLATION_RECHS, TRANSLATION_RECHS, 546, 60, 63);
    check(976562500ULL, normal, (struct chs_s){900, 128, 56},
          DTYPE_ATA, TRANSLATION_LBA, TRANSLATION_HOST, 900, 128, 56);
    /* Non-ATA heuristic: 16-bit input products must not wrap as int. */
    check(1ULL << 40, (struct chs_s){65535, 65535, 63}, empty,
          0, TRANSLATION_NONE, TRANSLATION_LBA, 1024, 255, 63);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-disk-translation-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-implicit-fallthrough", "-fsanitize=undefined",
                    "-fno-sanitize-recover=undefined", str(c), "-o", str(exe)],
                   check=True)
    subprocess.run([str(exe)], check=True)
print("SeaBIOS disk geometry translation: 18 cases passed")
