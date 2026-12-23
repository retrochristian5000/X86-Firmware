#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the whole-program probe uses the firmware compiler and linker."""
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class CompilerProbeTests(unittest.TestCase):

    def test_firmware_integer_abi(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = str(pathlib.Path(tmp) / 'types.o')
            tested = 0
            for name in ('gcc', 'clang'):
                cc = shutil.which(name)
                if not cc:
                    continue
                for mode in ('-m16', '-m32', '-m64'):
                    with self.subTest(compiler=name, mode=mode):
                        command = [cc, mode, '-ffreestanding', '-fno-pie',
                                   '-Werror', '-std=gnu89',
                                   '-I' + str(ROOT / 'src'),
                                   '-x', 'c', '-c', '-o', output, '-']
                        if mode != '-m64':
                            command.insert(2, '-march=i386')
                        smoke = subprocess.run(
                            command, input='int f(void) { return 0; }\n',
                            text=True, capture_output=True)
                        if smoke.returncode:
                            continue
                        result = subprocess.run(
                            command, input='#include "types.h"\n',
                            text=True, capture_output=True)
                        if mode == '-m64':
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn('firmware_ilp32', result.stderr)
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            tested += 1
            if not tested:
                self.skipTest('No compiler supports the x86 firmware ABI')

    def test_compact_flat_size_policy(self):
        cc = shutil.which('gcc')
        make = shutil.which('make')
        if not cc or not make:
            self.skipTest('GNU compiler and make required')
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            probe = subprocess.run(
                [cc, '-m32', '-march=i386', '-ffreestanding', '-Oz',
                 '-Werror', '-x', 'c', '-c', '-o', os.devnull, '-'],
                input='int f(void) { return 1; }\n', text=True,
                capture_output=True)
            fallback = root / 'old-gcc'
            fallback.write_text(
                '#!/bin/sh\n'
                'for arg do test "$arg" != -Oz || exit 1; done\n'
                'exec "' + cc + '" "$@"\n')
            fallback.chmod(0o755)
            clang_macro = root / 'clang-macro'
            clang_macro.write_text(
                '#!/bin/sh\nexec "' + cc + '" -D__clang__=1 "$@"\n')
            clang_macro.chmod(0o755)

            def flags(size, qemu, compiler=cc, profile='default'):
                out = root / 'out'
                target = out / 'rom-flat-cflags.profile'
                subprocess.run([make, '--no-print-directory',
                                'OUT=' + str(out) + '/',
                                'KCONFIG_CONFIG=/dev/null',
                                'CONFIG_ROM_SIZE=' + str(size),
                                'CONFIG_QEMU=' + qemu,
                                'CC=' + str(compiler),
                                'ROM_FLAT_SIZE_PROFILE=' + profile,
                                str(target)], cwd=ROOT, check=True,
                               capture_output=True, text=True)
                return target.read_text().splitlines()

            self.assertEqual(flags(128, 'y'),
                             ['default', '-Oz' if not probe.returncode else ''])
            self.assertEqual(flags(256, 'y'), ['default', ''])
            self.assertEqual(flags(128, 'n'), ['default', ''])
            self.assertEqual(flags(128, 'y', fallback), ['default', ''])
            self.assertEqual(flags(128, 'y', clang_macro), ['default', ''])
            self.assertEqual(flags(128, 'y', profile='switch'),
                             ['switch', '-fno-jump-tables'])

    def test_native_gcc_probes_use_elf32(self):
        tools = {name: shutil.which(name) for name in ('gcc', 'ld', 'objcopy')}
        if not all(tools.values()):
            self.skipTest('GNU compiler and binutils required')
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            env = dict(os.environ, OUT=str(root / 'out'),
                       CC=tools['gcc'], LD=tools['ld'], OBJCOPY=tools['objcopy'])
            # Verify that the environment is capable of the required ABI.
            smoke = subprocess.run(
                [tools['gcc'], '-m32', '-march=i386', '-ffreestanding',
                 '-x', 'c', '-c', '-o', str(root / 'probe.o'), '-'],
                input='int f(void) { return 0; }\n', text=True,
                capture_output=True)
            if smoke.returncode:
                self.skipTest('GCC cannot compile ELF32 on this host')
            for cpu in ('i386', 'i486', 'i586', 'i686'):
                with self.subTest(cpu=cpu):
                    env['TEST_CFLAGS'] = (
                        '-m32 -march=' + cpu +
                        ' -ffreestanding -fno-pie -fno-stack-protector -Os')
                    result = subprocess.run(
                        ['sh', str(ROOT / 'scripts/test-build.sh')],
                        env=env, text=True, capture_output=True, check=True)
                    self.assertEqual(result.stdout.strip(), '0', result.stderr)

            # A failed compiler must not reuse the successful layout object.
            env['CC'] = 'false'
            result = subprocess.run(
                ['sh', str(ROOT / 'scripts/test-build.sh')],
                env=env, text=True, capture_output=True, check=True)
            self.assertEqual(result.stdout.strip(), '-1')


if __name__ == '__main__':
    unittest.main()
