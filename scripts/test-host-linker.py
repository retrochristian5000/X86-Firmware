#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise native linker capability, explicit failure and cache identity."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

SEED = Path(__file__).resolve().parents[1] / "seeds/ld.sh"


class HostLinkerTests(unittest.TestCase):
    def test_real_linker_and_explicit_provider(self):
        env = dict(os.environ)
        env.pop("SEABIOS_LD_SEED", None)
        # A cross firmware LD setting is unrelated to the host.
        env["LD"] = "false"

        def call(*args, explicit=None, check=True, path=None):
            local = env.copy()
            if explicit is not None:
                local["SEABIOS_LD_SEED"] = str(explicit)
            if path:
                local["PATH"] = str(path) + os.pathsep + local["PATH"]
            return subprocess.run([str(SEED), *map(str, args)], env=local,
                                  text=True, capture_output=True, check=check)

        real = call("--print-seed").stdout.strip()
        self.assertTrue(Path(real).is_file())
        with tempfile.TemporaryDirectory(prefix="seabios-ld-test-") as directory:
            work = Path(directory)
            decoy = work / "ld"
            decoy.write_text("#!/bin/sh\nexit 0\n")
            decoy.chmod(0o755)
            rejected = call("--check", explicit=decoy, check=False)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("explicit SEABIOS_LD_SEED is unusable", rejected.stderr)
            self.assertNotEqual(call("--print-seed", path=work).stdout.strip(), str(decoy))
            self.assertNotEqual(call("--check", explicit="", check=False).returncode, 0)

            # The provider's path can contain spaces and its name need
            # not be ld, provided it performs actual native links.
            provider = work / "native linker"
            marker = work / "provider-used"
            content = ("#!/bin/sh\nset -eu\nprintf 'used\\n' >> " +
                       shlex.quote(str(marker)) + "\nexec " + shlex.quote(real) + ' "$@"\n')
            provider.write_text(content)
            provider.chmod(0o755)
            self.assertEqual(call("--print-seed", explicit=provider).stdout.strip(), str(provider))
            self.assertGreaterEqual(len(marker.read_text().splitlines()), 2)
            output = work / "cached linkers"
            adapter = Path(call("--prepare", output, explicit=provider).stdout.strip())
            self.assertTrue(os.access(adapter, os.X_OK))
            self.assertEqual((adapter.parent / 'provider.path').read_text().strip(), str(provider))
            self.assertEqual(call("--prepare", output, explicit=provider).stdout.strip(), str(adapter))
            source = work / "hello.c"
            source.write_text("int main(void) { return 0; }\n")
            binary = work / "hello"
            count = len(marker.read_text().splitlines())
            subprocess.run(["cc", "-B" + str(adapter.parent) + "/", str(source),
                            "-o", str(binary)], check=True, env=env)
            subprocess.run([str(binary)], check=True)
            self.assertGreater(len(marker.read_text().splitlines()), count)
            provider.write_text(content + "# changed provider\n")
            self.assertNotEqual(call("--prepare", output, explicit=provider).stdout.strip(), str(adapter))


if __name__ == "__main__":
    unittest.main()
