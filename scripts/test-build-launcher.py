#!/usr/bin/env python3
"""Check standalone launcher routing without installing or running toolchains."""
import os
from pathlib import Path
import pty
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build.sh"


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.log = self.dir / "calls"
        self.make = self.dir / "chosen make"
        self.executable(self.make, """#!/bin/sh
if [ "$1" = --version ]; then echo 'GNU Make 4.4'; exit 0; fi
printf '%s\\n' "$*" >> "$MAKE_LOG"
for arg do case "$arg" in menuconfig) exit "${MENU_STATUS:-0}";; esac; done
exit 0
""")
        self.executable(self.dir / "uname", """#!/bin/sh
case "$1" in -s) echo Darwin;; -m) echo arm64;; esac
""")
        for tool in ("dirname", "cat"):
            (self.dir / tool).symlink_to(shutil.which(tool))
        self.env = dict(os.environ, PATH=str(self.dir), MAKE=str(self.make),
                        MAKE_LOG=str(self.log), SEABIOS_AUTO_PULL="0")
        for name in ("CROSS_PREFIX", "OUT", "CC", "AS", "LD", "OBJCOPY",
                     "OBJDUMP", "NM", "STRIP", "CPP"):
            self.env.pop(name, None)

    def executable(self, path, source):
        path.write_text(source)
        path.chmod(0o755)

    def run_build(self, *args, interactive=False, **env):
        fds = pty.openpty() if interactive else None
        try:
            return subprocess.run([str(BUILD), *args], cwd=self.dir,
                                  env=dict(self.env, **env),
                                  stdin=fds[1] if fds else subprocess.DEVNULL,
                                  stdout=fds[1] if fds else subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True, timeout=10)
        finally:
            if fds:
                for fd in fds:
                    os.close(fd)

    def test_help_needs_no_make(self):
        self.assertEqual(self.run_build("help", MAKE="/missing").returncode, 0)

    def test_config_needs_no_cross_tools(self):
        r = self.run_build("olddefconfig", "OUT=custom", "KCONFIG_CONFIG=.custom")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OUT=custom/ olddefconfig", self.log.read_text())
        self.assertNotIn("CROSS_PREFIX", self.log.read_text())

    def test_menu_only(self):
        r = self.run_build("menuconfig", interactive=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.log.read_text(), "OUT=out/ menuconfig\n")
        self.assertNotEqual(self.run_build("menuconfig").returncode, 0)

    def test_menu_diagnosis_needs_no_cross_tools(self):
        r = self.run_build("menuconfig-diagnose", interactive=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.log.read_text(), "OUT=out/ menuconfig-diagnose\n")
        self.assertNotEqual(self.run_build("menuconfig-diagnose").returncode, 0)

    def test_missing_cross_and_explicit_prefix(self):
        r = self.run_build("build")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no complete x86 ELF", r.stderr)
        self.assertFalse(self.log.exists())
        self.assertEqual(self.run_build("build", "CROSS_PREFIX=explicit-", "-j2").returncode, 0)
        self.assertIn("CROSS_PREFIX=explicit- all", self.log.read_text())

    def test_skip_incomplete_prefix(self):
        self.executable(self.dir / "i386-elf-gcc", "#!/bin/sh\necho i386-elf\n")
        for tool in ("gcc", "as", "ld", "objcopy", "objdump", "nm", "strip", "cpp"):
            self.executable(self.dir / ("i686-elf-" + tool), "#!/bin/sh\necho i686-elf\n")
        r = self.run_build("build")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("CROSS_PREFIX=i686-elf- all", self.log.read_text())

    def test_configure_build_does_not_continue_on_failure(self):
        r = self.run_build("configure-build", "CROSS_PREFIX=explicit-",
                           interactive=True, MENU_STATUS="7")
        self.assertEqual(r.returncode, 7)
        self.assertNotIn(" all", self.log.read_text())
        r = self.run_build("configure-build", "CROSS_PREFIX=explicit-", interactive=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.log.read_text().endswith("CROSS_PREFIX=explicit- all\n"))


if __name__ == "__main__":
    unittest.main()
