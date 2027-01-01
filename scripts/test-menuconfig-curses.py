#!/usr/bin/env python3
"""Exercise paired curses selection, Darwin SDK fallback and flag handling."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "scripts/kconfig/lxdialog/check-lxdialog.py"


class ProbeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.output = self.root / "flags.mk"
        self.log = self.root / "compiler.log"
        self.compiler = self.root / "fake compiler.py"
        self.compiler.write_text("""import json, os, pathlib, sys
args = sys.argv[1:]
with open(os.environ['PROBE_LOG'], 'a') as f:
    f.write(json.dumps(args) + '\\n')
source = sys.stdin.read()
assert 'newterm' in source and 'KEY_ENTER' in source
mode = os.environ['PROBE_MODE']
ok = (mode == 'sdk' and '-lncurses' in args and not any('stale' in a for a in args)
      or mode == 'wide' and '-lwide-test' in args and '-I/path with spaces' in args
      or mode == 'explicit' and '-lcustom' in args and '-I/custom path' in args)
if ok:
    pathlib.Path(args[args.index('-o')+1]).write_bytes(b'linked')
sys.exit(0 if ok else 1)
""")
        self.pkg = self.root / "fake pkg.py"
        self.pkg.write_text("""import sys
flag, package = sys.argv[1:]
if package == 'ncursesw':
    print('"-I/path with spaces"' if flag == '--cflags' else '-lwide-test')
else:
    print('-I/stale/include' if flag == '--cflags' else '-lstale')
""")
        self.env = dict(os.environ, PROBE_LOG=str(self.log))

    def run_probe(self, mode, override=(), pkg=None):
        pkg = pkg or f"{sys.executable} '{self.pkg}'"
        return subprocess.run(
            [sys.executable, str(CHECK), str(self.output), pkg,
             sys.executable, str(self.compiler), '-arch', 'arm64',
             '--link', '-isysroot', '/SDK with spaces', *override],
            env=dict(self.env, PROBE_MODE=mode), capture_output=True, text=True)

    def test_sdk_fallback_after_unusable_package(self):
        r = self.run_probe('sdk')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('WHP_CURSES_LIBS := -lncurses', self.output.read_text())
        log = self.log.read_text()
        self.assertIn('-lwide-test', log)
        self.assertIn('-lstale', log)
        self.assertIn('/SDK with spaces', log)
        self.assertNotIn('-print-file-name', log)

    def test_wide_package_flags_and_cache(self):
        r = self.run_probe('wide')
        self.assertEqual(r.returncode, 0, r.stderr)
        value = self.output.read_text()
        self.assertIn("'-I/path with spaces'", value)
        self.assertIn('WHP_CURSES_LIBS := -lwide-test', value)
        first = self.output.stat().st_mtime_ns
        self.assertEqual(self.run_probe('wide').returncode, 0)
        self.assertEqual(first, self.output.stat().st_mtime_ns)
        self.assertEqual(self.run_probe('sdk').returncode, 0)
        self.assertNotEqual(self.output.read_text(), value)

    def test_no_pkg_config_sdk(self):
        r = self.run_probe('sdk', pkg='/definitely/unavailable')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('-lncurses', self.output.read_text())

    def test_real_compiler_header_macro_and_library(self):
        lib = self.root / "test sdk with spaces"
        lib.mkdir()
        (lib / "curses.h").write_text("""#include <stdio.h>
typedef void SCREEN;
typedef void WINDOW;
extern WINDOW *stdscr;
#define TRUE 1
#define KEY_ENTER 343
SCREEN *newterm(const char *, FILE *, FILE *);
SCREEN *set_term(SCREEN *);
int keypad(WINDOW *, int);
int wgetch(WINDOW *);
char *tigetstr(const char *);
int endwin(void);
void delscreen(SCREEN *);
""")
        (lib / "curses.c").write_text("""#include "curses.h"
WINDOW *stdscr;
SCREEN *newterm(const char *t, FILE *o, FILE *i) {return 0;}
SCREEN *set_term(SCREEN *s) {return s;}
int keypad(WINDOW *w, int i) {return 0;}
int wgetch(WINDOW *w) {return 0;}
char *tigetstr(const char *name) {return 0;}
int endwin(void) {return 0;}
void delscreen(SCREEN *s) {}
""")
        subprocess.run(["cc", "-c", str(lib / "curses.c"),
                        "-o", str(lib / "curses.o")], check=True)
        subprocess.run(["ar", "rcs", str(lib / "libwhpcurses.a"),
                        str(lib / "curses.o")], check=True)
        r = subprocess.run([sys.executable, str(CHECK), str(self.output), "false",
                            "cc", "--link", "--override", "-I" + str(lib),
                            "--libs", "-L" + str(lib), "-lwhpcurses"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("'-DCURSES_LOC=<curses.h>'", self.output.read_text())

    def test_explicit_selection_and_no_fallback(self):
        args = ('--override', '-I/custom path', '--libs', '-lcustom')
        r = self.run_probe('explicit', args)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("'-I/custom path'", self.output.read_text())
        before = self.output.read_text()
        self.log.unlink()
        r = self.run_probe('sdk', args)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn('-lncurses', self.log.read_text())
        self.assertEqual(self.output.read_text(), before)


if __name__ == "__main__":
    unittest.main()
