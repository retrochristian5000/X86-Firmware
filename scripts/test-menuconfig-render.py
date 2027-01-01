#!/usr/bin/env python3
"""Build and run a native curses rendering test with the selected library."""
import errno
import fcntl
import locale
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
compiler += shlex.split(os.environ.get("WHP_RENDER_CFLAGS", ""))
pdcurses = bool(os.environ.get("WHP_TEST_PDCURSES"))

with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / "render"
    subprocess.run([*compiler, "-DKBUILD_NO_NLS", "-I", str(src),
                    *shlex.split(flags["WHP_CURSES_CFLAGS"]),
                    str(root / "scripts/test-menuconfig-render.c"),
                    *[str(src / name) for name in
                      ("util.c", "inputbox.c", "textbox.c", "menubox.c", "checklist.c", "yesno.c")],
                    *shlex.split(flags["WHP_CURSES_LIBS"]),
                    "-o", str(binary)], check=True)
    # Build deliberately incomplete terminfo descriptions. Test the native
    # default, forced ASCII, missing ACS, incomplete and aliased shapes.
    database = Path(tmp) / "terminfo"
    source = Path(tmp) / "whp.ti"
    source.write_text(
        "whp-noacs|WHP missing graphics,\n"
        "    acsc@, smacs@, rmacs@, use=xterm-256color,\n"
        "whp-partialacs|WHP partial graphics,\n"
        "    acsc=qq, use=xterm-256color,\n"
        "whp-aliasacs|WHP aliased corner and line,\n"
        "    acsc=lqmmkkjjqqxxttuu, use=xterm-256color,\n"
        "whp-nosmacs|WHP no graphics switching,\n"
        "    smacs@, rmacs@, use=xterm-256color,\n"
        "whp-smallpalette|WHP eight pairs,\n"
        "    colors#8, pairs#8, use=xterm-256color,\n"
        "whp-tinypalette|WHP two pairs,\n"
        "    colors#8, pairs#2, use=xterm-256color,\n"
        "whp-ncv|WHP incompatible color video attributes,\n"
        "    ncv#288, use=xterm-256color,\n"
    )
    if not pdcurses:
        subprocess.run(["tic", "-o", str(database), str(source)], check=True)
    cases = [
        ("unknown-theme", "xterm-256color", "auto", "native"),
        ("mono", "xterm-256color", "auto", "native"),
        ("unknown-theme", "xterm-256color", "ascii", "ascii"),
        ("unknown-theme", "whp-noacs", "auto", "ascii"),
        ("unknown-theme", "whp-partialacs", "auto", "ascii"),
        ("unknown-theme", "whp-aliasacs", "auto", "ascii"),
        ("unknown-theme", "whp-nosmacs", "auto", "ascii"),
    ]
    # Pick an actually available UTF-8 locale, not an OS-specific spelling.
    for utf8 in ("C.UTF-8", "en_US.UTF-8", "UTF-8"):
        try:
            locale.setlocale(locale.LC_CTYPE, utf8)
            break
        except locale.Error:
            continue
    else:
        raise RuntimeError("No UTF-8 locale for mixed-width rendering test")
    cases = [(*case, "C") for case in cases] + [
        ("unknown-theme", "xterm-256color", "auto", "native", utf8),
        ("unknown-theme", "xterm-256color", "ascii", "ascii", utf8),
    ]
    cases = [(*case, "normal") for case in cases] + [
        ("classic", "xterm-256color", "auto", "native", "C", "normal"),
        ("blackbg", "xterm-256color", "auto", "native", "C", "normal"),
        ("unknown-theme", "whp-smallpalette", "auto", "native", "C", "normal"),
        ("blackbg", "whp-smallpalette", "auto", "native", "C", "normal"),
        ("unknown-theme", "whp-tinypalette", "auto", "native", "C", "fallback"),
        ("unknown-theme", "whp-ncv", "auto", "ascii", "C", "no-bold"),
    ]
    if pdcurses:
        # PDCursesMod has no terminfo database. Exercise the common
        # rendering contract, not ncurses-specific fake terminfo entries.
        cases = [
            (theme, "xterm-256color", "auto", "ascii", loc, "normal")
            for theme in ("unknown-theme", "classic", "blackbg", "mono")
            for loc in ("C", utf8)
        ]
    cases = [(*case, "auto") for case in cases] + [
        ("unknown-theme", "xterm-256color", "ascii", "ascii", utf8, "normal", "ascii"),
    ]
    for index, (mode, terminal, glyph_mode, expected, loc, palette, textmode) in enumerate(cases):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        env = dict(os.environ, TERM=terminal, MENUCONFIG_COLOR=mode,
                   MENUCONFIG_GLYPHS=glyph_mode, MENUCONFIG_TEXT=textmode,
                   LINES="30", COLUMNS="100", LC_ALL=loc)
        snapshot_dir = os.environ.get("WHP_RENDER_SNAPSHOT_DIR")
        if snapshot_dir:
            snapshot = Path(snapshot_dir) / f"{index:02d}.cells"
            snapshot.unlink(missing_ok=True)
            env["WHP_RENDER_SNAPSHOT"] = str(snapshot)
        if textmode != "ascii" and loc != "C" and "-lncursesw" in shlex.split(flags["WHP_CURSES_LIBS"]):
            env["WHP_TEST_REQUIRE_WIDE"] = "1"
        if terminal.startswith("whp-"):
            env["TERMINFO"] = str(database)
        p = subprocess.Popen([str(binary), mode, expected, palette], stdin=slave, stdout=slave,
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
                mode, terminal, glyph_mode, loc, bytes(data[-1500:]))
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            os.close(master)
        print("SeaBIOS menuconfig rendering:", mode, terminal, glyph_mode, loc, "passed")
