#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check the shared JPEG MCU color conversion, including stride and saturation."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / "src/jpeg.c").read_text()
body = source[source.index("// Clamp samples before storing"):]
checks = r"""
#include <assert.h>
#include <string.h>
static int clip(int c)
{
    return c < 0 ? 0 : c > 255 ? 255 : c;
}
static void reference(int *mcu, unsigned char *dst, int stride, int bpp)
{
    static const int add[2][2] = {{3, 0}, {1, 2}};
    for (int row = 0; row < 16; row++) {
        for (int col = 0; col < 16; col++) {
            int y = mcu[((row / 8) * 2 + col / 8) * 64
                        + (row % 8) * 8 + col % 8];
            int chroma = (row / 2) * 8 + col / 2;
            int cb = mcu[256 + chroma], cr = mcu[320 + chroma];
            int cg = (50 * cb + 130 * cr + 128) >> 8;
            unsigned char *p = dst + row * stride + col * bpp;
            if (bpp == 2) {
                int d = add[row % 2][col % 2];
                int r = clip(y + cr + 2 * d + 1) / 8;
                int g = clip(y - cg + d) / 4;
                int b = clip(y + cb + 2 * d + 1) / 8;
                int color = r * 2048 + g * 32 + b;
                p[0] = color % 256;
                p[1] = color / 256;
            } else if (bpp == 3) {
                p[0] = clip(y + cb);
                p[1] = clip(y - cg);
                p[2] = clip(y + cr);
            } else {
                p[0] = clip(y + cr);
                p[1] = clip(y - cg);
                p[2] = clip(y + cb);
                p[3] = 0;
            }
        }
    }
}
int main(void)
{
    int mcu[384];
    unsigned char actual[16 * 128 + 2], expected[sizeof(actual)];
    for (int pattern = 0; pattern < 256; pattern++) {
        for (int n = 0; n < 256; n++)
            mcu[n] = ((n * 13 + pattern * 7) % 384) - 64;
        for (int n = 256; n < 384; n++)
            mcu[n] = ((n * 17 + pattern * 11) % 513) - 256;
        for (int bpp = 2; bpp <= 4; bpp++) {
            for (int pad = 0; pad <= 3; pad++) {
                int stride = 16 * bpp + pad;
                memset(actual, 0xa5, sizeof(actual));
                memset(expected, 0xa5, sizeof(expected));
                col221111(mcu, actual + 1, stride, bpp);
                reference(mcu, expected + 1, stride, bpp);
                assert(!memcmp(actual, expected, sizeof(actual)));
            }
        }
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-jpeg-color-") as tmp:
    c = Path(tmp) / "test.c"
    exe = Path(tmp) / "test"
    c.write_text(body + checks)
    subprocess.run(["cc", "-std=gnu11", "-Os", "-Wall", "-Wextra", "-Werror",
                    str(c), "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print("JPEG color conversion: 3,072 MCU cases and 786,432 pixels passed")

# A minimal baseline 4:2:0 JPEG with two neutral-color MCUs. Build the
# fixture from markers rather than requiring an image library or a binary.
def segment(marker, payload):
    return bytes((255, marker)) + (len(payload) + 2).to_bytes(2, "big") + payload

fixture = (
    bytes((255, 216))
    + segment(0xdb, bytes((0,)) + bytes((1,)) * 64)
    + segment(0xc0, bytes((8, 0, 16, 0, 32, 3,
                          1, 0x22, 0, 2, 0x11, 0, 3, 0x11, 0)))
    + segment(0xc4, bytes((0, 1)) + bytes(15) + bytes((0,))
              + bytes((0x10, 1)) + bytes(15) + bytes((0,)))
    + segment(0xda, bytes((3, 1, 0, 2, 0, 3, 0, 0, 63, 0)))
    + bytes(3) + bytes((255, 217))
)
shim = r"""
#include <stdlib.h>
#include <string.h>
#define __MALLOC_H
#define __UTIL_H
#define __STRING_H
static inline void *malloc_tmphigh(size_t n) { return malloc(n); }
"""
full = r"""
#include <assert.h>
#include <stdio.h>
struct jpeg_decdata;
struct jpeg_decdata *jpeg_alloc(void);
int jpeg_decode(struct jpeg_decdata *, unsigned char *);
void jpeg_get_size(struct jpeg_decdata *, int *, int *);
int jpeg_show(struct jpeg_decdata *, unsigned char *, int, int, int, int);
int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *f = fopen(argv[1], "rb");
    assert(f);
    unsigned char jpeg[512] = {0};
    assert(fread(jpeg, 1, sizeof(jpeg), f) > 0);
    fclose(f);
    for (int bpp = 2; bpp <= 4; bpp++) {
        struct jpeg_decdata *dec = jpeg_alloc();
        assert(dec && !jpeg_decode(dec, jpeg));
        int w, h;
        jpeg_get_size(dec, &w, &h);
        assert(w == 32 && h == 16);
        int stride = w * bpp + 3;
        unsigned char dst[16 * (32 * 4 + 3) + 2];
        unsigned char expected[sizeof(dst)];
        memset(dst, 0xa5, sizeof(dst));
        memset(expected, 0xa5, sizeof(expected));
        assert(!jpeg_show(dec, dst + 1, w, h, bpp * 8, stride));
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                unsigned char *p = expected + 1 + y * stride + x * bpp;
                if (bpp == 2) {
                    p[0] = 0x10;
                    p[1] = 0x84;
                } else {
                    p[0] = p[1] = p[2] = 0x80;
                    if (bpp == 4)
                        p[3] = 0;
                }
            }
        }
        assert(!memcmp(dst, expected, sizeof(dst)));
        free(dec);
    }
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="seabios-jpeg-decode-") as tmp:
    work = Path(tmp)
    (work / "shim.h").write_text(shim)
    (work / "test.c").write_text(full)
    (work / "fixture.jpg").write_bytes(fixture)
    subprocess.run(["cc", "-std=gnu11", "-Os", "-include",
                    str(work / "shim.h"), str(root / "src/jpeg.c"),
                    str(work / "test.c"), "-o", str(work / "test")],
                   check=True)
    subprocess.run([str(work / "test"), str(work / "fixture.jpg")], check=True)
print("JPEG full decode: two MCUs in RGB565, BGR24 and RGB32 passed")
