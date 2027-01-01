#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise real Kconfig and firmware Make rules in a disposable output tree."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


class IncrementalTests(unittest.TestCase):
    def test_config_switch_and_offset_generator(self):
        # Work on a copy so changing the generator never edits the checkout.
        with tempfile.TemporaryDirectory(prefix="seabios-incremental-") as temp:
            work = Path(temp)
            for name in ("src", "vgasrc", "scripts"):
                shutil.copytree(ROOT / name, work / name)
            shutil.copy2(ROOT / "Makefile", work)
            env = os.environ.copy()
            for key in ("MAKEFLAGS", "MFLAGS", "KCONFIG_CONFIG"):
                env.pop(key, None)

            def build(config, target, *args):
                result = subprocess.run(
                    ["make", "-j2", "OUT=out/", f"KCONFIG_CONFIG={config}", *args, target],
                    cwd=work, env=env, text=True, capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            first, second = work / "first.config", work / "second.config"
            build(first.name, "olddefconfig")
            initial = first.read_text()
            self.assertIn("CONFIG_DEBUG_LEVEL=1", initial)
            second.write_text(initial.replace("CONFIG_DEBUG_LEVEL=1",
                                              "CONFIG_DEBUG_LEVEL=2"))
            build(second.name, "olddefconfig")
            # Both saved configs predate the header even on 1-second mtimes.
            time.sleep(1.1)
            header = work / "out/autoconf.h"
            build(first.name, "out/autoconf.h")
            self.assertIn("#define CONFIG_DEBUG_LEVEL 1", header.read_text())
            self.assertLess(second.stat().st_mtime, header.stat().st_mtime)
            build(second.name, "out/autoconf.h")
            self.assertIn("#define CONFIG_DEBUG_LEVEL 2", header.read_text())
            unchanged = header.stat().st_mtime_ns
            build(second.name, "out/autoconf.h")
            self.assertEqual(header.stat().st_mtime_ns, unchanged)

            # Direct Kconfig calls must not leave a misleading snapshot.
            build(first.name, "silentoldconfig")
            self.assertIn("#define CONFIG_DEBUG_LEVEL 1", header.read_text())
            build(second.name, "out/autoconf.h")
            self.assertIn("#define CONFIG_DEBUG_LEVEL 2", header.read_text())

            offsets = work / "out/asm-offsets.h"
            build(second.name, "out/asm-offsets.h")
            unchanged = offsets.stat().st_mtime_ns
            build(second.name, "out/asm-offsets.h")
            self.assertEqual(offsets.stat().st_mtime_ns, unchanged)
            time.sleep(1.1)
            (work / "scripts/gen-offsets.sh").touch()
            changed = build(second.name, "out/asm-offsets.h")
            self.assertIn("Generating offset file", changed)
            self.assertNotIn("Compiling to assembler", changed)

            # An obsolete .d entry must not block a source that no longer
            # includes a removed header.
            probe = work / "src/incremental-probe.c"
            dependency = work / "src/incremental-probe.h"
            dependency.write_text("#define VALUE 7\n")
            probe.write_text('#include "incremental-probe.h"\nint value = VALUE;\n')
            build(second.name, "out/src/incremental-probe.o")
            dependency.unlink()
            probe.write_text("int value = 8;\n")
            self.assertIn("Compile checking", build(
                second.name, "out/src/incremental-probe.o"))
            self.assertNotIn("Compile checking", build(
                second.name, "out/src/incremental-probe.o"))

            # A command-line source-list change can remove a translation
            # unit without making any remaining file newer.
            probe.write_text("int value __attribute__((externally_visible)) = 8;\n")
            (work / "src/incremental-other.c").write_text(
                "int other __attribute__((externally_visible)) = 1;\n")
            whole = "out/ccode16.o"
            build(second.name, whole,
                  "SRC16=incremental-probe.c incremental-other.c")
            def symbols():
                return subprocess.check_output(["nm", whole], cwd=work, text=True)
            self.assertRegex(symbols(), r"(?m)\bother$")
            build(second.name, whole, "SRC16=incremental-probe.c")
            self.assertNotRegex(symbols(), r"(?m)\bother$")
            self.assertNotIn("Compiling whole program", build(
                second.name, whole, "SRC16=incremental-probe.c"))


if __name__ == "__main__":
    unittest.main()
