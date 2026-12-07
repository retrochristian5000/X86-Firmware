#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Exercise the production BIOS geometry parser and invalid-record filtering."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / "src/boot.c").read_text()
geometry_type = src[src.index("typedef struct BootDeviceLCHS {"):
                    src.index("static BootDeviceLCHS *BiosGeometry")]
parser = src[src.index("static char *\nparse_u32("):
             src.index("static void\nloadBiosGeometry(")]
lookup = src[src.index("static BootDeviceLCHS *\nboot_lchs_find("):
             src.index("int boot_lchs_find_pci_device(")]
stub = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint32_t u32;
#define dprintf(...) ((void)0)
"""
state = r"""
static BootDeviceLCHS entries[3], *BiosGeometry = entries;
static int BiosGeometryCount = 3;
static int glob_prefix(const char *a, const char *b)
{
    return !strcmp(a, b);
}
"""
checks = r"""
static void check(char *input, u32 c, u32 h, u32 s)
{
    BootDeviceLCHS g = { .name = "disk" };
    int ret = parse_bios_geometry(&g, input);
    assert((ret == 0) == (c != 0));
    assert(g.lcyls == c && g.lheads == h && g.lsecs == s);
}
int main(void)
{
    check("900 128 56", 900, 128, 56);
    check("1024 255 63", 1024, 255, 63);
    check("1024 16 63", 1024, 16, 63);
    check("1 1 1", 1, 1, 1);
    check("65536 16 63", 1024, 16, 63);
    check("4294967295 16 63", 1024, 16, 63);
    check("100  16\t63\r", 100, 16, 63);
    check("0 16 63", 0, 0, 0);
    check("100 0 63", 0, 0, 0);
    check("100 16 0", 0, 0, 0);
    check("100 256 63", 0, 0, 0);
    check("100 65552 63", 0, 0, 0);
    check("100 16 65599", 0, 0, 0);
    check("4294967297 16 63", 0, 0, 0);
    check("100 4294967312 63", 0, 0, 0);
    check("100x16 63", 0, 0, 0);
    check("100 16 63x", 0, 0, 0);
    check("100 16 63 7", 0, 0, 0);
    check("100 16", 0, 0, 0);
    check("100 -16 63", 0, 0, 0);
    check("", 0, 0, 0);
    check(NULL, 0, 0, 0);
    entries[0].name = entries[1].name = "same-disk";
    entries[2].name = "other-disk";
    assert(parse_bios_geometry(&entries[0], "100 65552 63") < 0);
    assert(!parse_bios_geometry(&entries[1], "100 16 63"));
    assert(!parse_bios_geometry(&entries[2], "90 32 63"));
    assert(boot_lchs_find("same-disk") == &entries[1]);
    assert(boot_lchs_find("other-disk") == &entries[2]);
    assert(!boot_lchs_find("absent"));
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-host-geometry-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(stub + geometry_type + state + parser + lookup + checks)
    subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("Host BIOS geometry parsing and lookup checks passed")
