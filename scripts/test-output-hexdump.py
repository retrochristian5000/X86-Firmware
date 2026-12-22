#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check the firmware hexdump against buffers ending at a guard page."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'src/output.c').read_text()


def function(name, prefix):
    start = source.index(prefix + '\n' + name + '(')
    end = source.index('\n}', start) + 2
    return source[start:end]


stub = r"""
#define _GNU_SOURCE
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
typedef unsigned char u8;
typedef unsigned int u32;
struct putcinfo { int dummy; };
static struct putcinfo debuginfo;
static char output[1024];
static unsigned used, flushed;
#define putc firmware_putc
static void putc(struct putcinfo *info, char c)
{
    (void)info;
    assert(used + 1 < sizeof(output));
    output[used++] = c;
    output[used] = 0;
}
static void debug_flush(void)
{
    flushed++;
}
"""
code = '\n'.join((function('putsinglehex', 'static inline void'),
                  function('puthex', 'static void'),
                  function('hexdump', 'void')))
checks = r"""
int main(void)
{
    long pagesize = sysconf(_SC_PAGESIZE);
    assert(pagesize > 0);
    u8 *p = mmap(NULL, pagesize * 2, PROT_READ | PROT_WRITE,
                 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(p != MAP_FAILED);
    assert(!mprotect(p + pagesize, pagesize, PROT_NONE));
    if (!CONFIG_DEBUG_LEVEL) {
        hexdump(p + pagesize, 1);
        assert(used == 0 && flushed == 0);
    } else {
        for (int len = 0; len <= 40; len++) {
            u8 *data = p + pagesize - len;
            for (int i = 0; i < len; i++)
                data[i] = 0x80 + i;
            used = flushed = 0;
            hexdump(data, len);
            char expected[1024] = "";
            char *out = expected;
            for (int i = 0; i < len; i += 4) {
                if (i % 32 == 0)
                    out += sprintf(out, "\n%08x:", i);
                else
                    *out++ = ' ';
                int last = i + 4 < len ? i + 4 : len;
                for (int j = last - 1; j >= i; j--)
                    out += sprintf(out, "%02x", data[j]);
            }
            strcpy(out, "\n");
            assert(!strcmp(output, expected) && flushed == 1);
        }
    }
    assert(!munmap(p, pagesize * 2));
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix='seabios-hexdump-') as temp:
    work = Path(temp)
    (work / 'test.c').write_text(stub + code + checks)
    for level in (1, 0):
        subprocess.run(['cc', '-std=gnu99', '-Wall', '-Wextra', '-Werror',
                        '-Wno-implicit-fallthrough',
                        f'-DCONFIG_DEBUG_LEVEL={level}',
                        str(work / 'test.c'), '-o', str(work / 'test')],
                       check=True)
        subprocess.run([str(work / 'test')], check=True)
print('Firmware hexdump: 41 lengths and disabled-debug guard page passed')
