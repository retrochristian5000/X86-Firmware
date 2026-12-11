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
