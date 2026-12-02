#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
"""Verify the actual diagnostic macros without a firmware toolchain."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'src/output.h').read_text()
start = source.index('#define dprintf(')
end = source.index('#define warn_invalid(', start)
config = (root / 'src/config.h').read_text()
levels = '\n'.join(line for line in config.splitlines()
                   if line.startswith('#define DEBUG_')) + '\n'
macros = levels + source[start:end]
stub = r"""
#include <stdarg.h>
#include <stdio.h>
#include <assert.h>
#include <string.h>
static char output[128];
static unsigned used;
struct bregs { int unused; };
static unsigned entries, isrs, stubs;
static void __debug_enter(struct bregs *regs, const char *name)
{
    (void)regs; (void)name;
    entries++;
}
static void __debug_isr(const char *name)
{
    (void)name;
    isrs++;
}
static void __debug_stub(struct bregs *regs, int line, const char *name)
{
    (void)regs; (void)line; (void)name;
    stubs++;
}
static void __dprintf(const char *fmt, ...)
{
    va_list args;
    va_start(args, fmt);
    int n = vsnprintf(output + used, sizeof(output) - used, fmt, args);
    va_end(args);
    assert(n >= 0 && (unsigned)n < sizeof(output) - used);
    used += n;
}
"""
checks = r"""
int main(void)
{
    int evaluated = 0;
    dprintf(3, "trace %d\n", ++evaluated);
    warn_printf("fallback\n");
    error_printf("status=%d\n", ++evaluated);
#if CONFIG_DEBUG_LEVEL == 0
    assert(!evaluated && !used);
#elif CONFIG_DEBUG_LEVEL < 3
    assert(evaluated == 1);
    assert(!strcmp(output, "WARNING: fallback\nERROR: status=1\n"));
#else
    assert(evaluated == 2);
    assert(!strcmp(output, "trace 1\nWARNING: fallback\nERROR: status=2\n"));
#endif
    struct bregs regs = { 0 };
    debug_enter(&regs, DEBUG_HDL_19);
    debug_enter(&regs, 1);
    debug_enter(&regs, 0);
    debug_isr(DEBUG_ISR_02);
    debug_isr(DEBUG_ISR_08);
    debug_stub(&regs);
    assert(entries == (CONFIG_DEBUG_LEVEL >= 2 ? 2u : 0u));
    assert(isrs == (CONFIG_DEBUG_LEVEL >= 2 ? 1u : 0u)
                   + (CONFIG_DEBUG_LEVEL >= 20 ? 1u : 0u));
    assert(stubs == (CONFIG_DEBUG_LEVEL >= 2 ? 1u : 0u));
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix='seabios-log-') as temp:
    work = Path(temp)
    (work / 'test.c').write_text(stub + macros + checks)
    for level in (0, 1, 2, 3, 9, 20):
        subprocess.run(['cc', '-std=gnu99', '-Wall', '-Wextra', '-Werror',
                        f'-DCONFIG_DEBUG_LEVEL={level}',
                        str(work / 'test.c'), '-o', str(work / 'test')],
                       check=True)
        subprocess.run([str(work / 'test')], check=True)
print('Firmware severity and verbosity gates passed')
