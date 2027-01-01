#!/usr/bin/env python3
"""Build and run a native curses rendering test with the selected library."""
import errno
import fcntl
import os
from pathlib import Path
import pty
import select
import shlex
import struct
import subprocess
import sys
import tempfile
import termios
import time

root = Path(__file__).resolve().parents[1]
src = root / "scripts/kconfig/lxdialog"
flags = dict(line.split(" := ", 1) for line in
             Path(sys.argv[1]).read_text().splitlines() if " := " in line)
compiler = shlex.split(os.environ.get("HOSTCC", "cc"))

with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / "render"
    subprocess.run([*compiler, "-DKBUILD_NO_NLS", "-I", str(src),
                    *shlex.split(flags["WHP_CURSES_CFLAGS"]),
                    str(root / "scripts/test-menuconfig-render.c"),
                    *[str(src / name) for name in
                      ("util.c", "inputbox.c", "textbox.c", "menubox.c", "checklist.c")],
                    *shlex.split(flags["WHP_CURSES_LIBS"]),
                    "-o", str(binary)], check=True)
    # Build deliberately incomplete terminfo descriptions. Test the native
    # default, forced ASCII, missing ACS, and one available graphics glyph.
    database = Path(tmp) / "terminfo"
    source = Path(tmp) / "whp.ti"
    source.write_text(
        "whp-noacs|WHP missing graphics,\n"
        "    acsc@, smacs@, rmacs@, use=xterm-256color,\n"
        "whp-partialacs|WHP partial graphics,\n"
        "    acsc=qq, use=xterm-256color,\n"
        "whp-nosmacs|WHP no graphics switching,\n"
        "    smacs@, rmacs@, use=xterm-256color,\n"
    )
    subprocess.run(["tic", "-o", str(database), str(source)], check=True)
    cases = [
        ("unknown-theme", "xterm-256color", "auto", "native"),
        ("mono", "xterm-256color", "auto", "native"),
        ("unknown-theme", "xterm-256color", "ascii", "ascii"),
        ("unknown-theme", "whp-noacs", "auto", "ascii"),
        ("unknown-theme", "whp-partialacs", "auto", "partial"),
        ("unknown-theme", "whp-nosmacs", "auto", "ascii"),
    ]
    for mode, terminal, glyph_mode, expected in cases:
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        env = dict(os.environ, TERM=terminal, MENUCONFIG_COLOR=mode,
                   MENUCONFIG_GLYPHS=glyph_mode,
                   LINES="30", COLUMNS="100", LC_ALL="C")
        if terminal.startswith("whp-"):
            env["TERMINFO"] = str(database)
        p = subprocess.Popen([str(binary), mode, expected], stdin=slave, stdout=slave,
                             stderr=slave, env=env)
        os.close(slave)
        data = bytearray()
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if not select.select([master], [], [], 0.1)[0]:
                    if p.poll() is not None:
                        break
                    continue
                try:
                    chunk = os.read(master, 4096)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                data.extend(chunk)
            assert p.wait(timeout=2) == 0 and b"rendering checks passed" in data, (
                mode, terminal, glyph_mode, bytes(data[-1500:]))
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            os.close(master)
        print("SeaBIOS menuconfig rendering:", mode, terminal, glyph_mode, "passed")
