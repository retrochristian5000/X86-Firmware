#!/usr/bin/env python3
"""Exercise the built native mconf in a real pseudo-terminal."""
import errno
import fcntl
import os
from pathlib import Path
import pty
import select
import signal
import struct
import subprocess
import sys
import termios
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(sys.argv[1]).resolve()
CONFIG = Path(sys.argv[2]).resolve()


def environment(term, lines, cols):
    return dict(os.environ, TERM=term, LINES=str(lines), COLUMNS=str(cols),
                KCONFIG_CONFIG=str(CONFIG), srctree=str(ROOT), LC_ALL="C")


def run_pty(rows, cols, term, env_rows, env_cols, interactive=False, diagnose=False):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    env = environment(term, env_rows, env_cols)
    if diagnose:
        env.update(MENUCONFIG_TEXT="ascii", MENUCONFIG_GLYPHS="ascii",
                   MENUCONFIG_COLOR="mono")
    arg = "--diagnose" if diagnose else str(ROOT / "src/Kconfig")
    p = subprocess.Popen([str(BINARY), arg],
                         cwd=ROOT, stdin=slave, stdout=slave, stderr=slave,
                         env=env)
    os.close(slave)
    data = bytearray()
    start = time.monotonic()
    sent = answered = False
    try:
        while time.monotonic() - start < 12:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    chunk = os.read(master, 4096)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                data.extend(chunk)
            if interactive and not sent and data and time.monotonic() - start > 0.5:
                os.write(master, b"\t\r")  # Exit button, Terminal carriage return.
                sent = True
            if interactive and sent and not answered and b"Do you wish to save" in data:
                os.write(master, b"n")
                answered = True
            if p.poll() is not None:
                break
        if p.poll() is None:
            p.wait(timeout=2)
        return p.returncode, bytes(data)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        os.close(master)


# 100x30 actual TTY wins even when Terminal inherited a tiny old geometry.
rc, output = run_pty(30, 100, "xterm-256color", 6, 12, True)
assert rc == 0 and b"End of the configuration" in output, (rc, output[-2000:])
# Conversely, an actual small terminal is not rescued by fake env geometry.
rc, output = run_pty(10, 40, "xterm-256color", 80, 120)
assert rc != 0 and b"display is too small" in output, (rc, output[-1000:])
if not os.environ.get("WHP_TEST_PDCURSES"):
    rc, output = run_pty(30, 100, "whp-nonexistent-terminal", 30, 100)
    assert rc != 0 and b"Unable to initialize terminal" in output, (rc, output[-1000:])
r = subprocess.run([str(BINARY), str(ROOT / "src/Kconfig")],
                   cwd=ROOT, env=environment("xterm-256color", 30, 100),
                   stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
assert r.returncode != 0 and b"interactive terminal" in r.stderr

# The diagnosis is available even for a too-small terminal and never
# opens the user's configuration. The reported mode is the runtime choice.
before = CONFIG.read_bytes()
rc, output = run_pty(10, 40, "xterm-256color", 90, 120, diagnose=True)
assert rc == 0 and b"SeaBIOS menuconfig diagnostics" in output, (rc, output)
assert b"Runtime provider:" in output and b"10 rows x 40 columns" in output
assert b"Effective graphics: ASCII" in output
assert b"Effective text: ASCII replacements" in output
assert b"Effective color: monochrome" in output
assert CONFIG.read_bytes() == before

# The save dialog must cancel without destroying the active SCREEN.
# External SIGINT is delivered while wgetch is blocked, not inside an
# unsafe curses signal handler. Use a deliberately incomplete config.
with tempfile.TemporaryDirectory() as tmp:
    config = Path(tmp) / "unsaved.config"
    config.write_text("")
    env = dict(environment("xterm-256color", 30, 100),
               KCONFIG_CONFIG=str(config))
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
    p = subprocess.Popen([str(BINARY), str(ROOT / "src/Kconfig")], cwd=ROOT,
                         stdin=slave, stdout=slave, stderr=slave, env=env)
    os.close(slave)

    def until(marker):
        data = bytearray()
        deadline = time.monotonic() + 10
        while marker not in data and time.monotonic() < deadline:
            if not select.select([master], [], [], 0.1)[0]:
                if p.poll() is not None:
                    break
                continue
            try:
                data.extend(os.read(master, 4096))
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                break
        assert marker in data, (marker, bytes(data[-2500:]), p.poll())

    try:
        until(b"Arrow keys")
        if not os.environ.get("WHP_TEST_PDCURSES"):
            # Change the PTY dimensions while mconf is blocked in wgetch.
            # Popen has no controlling terminal on these runners: signal
            # the child explicitly after TIOCSWINSZ.
            def resize(rows, cols):
                fcntl.ioctl(master, termios.TIOCSWINSZ,
                            struct.pack("HHHH", rows, cols, 0, 0))
                p.send_signal(signal.SIGWINCH)

            resize(10, 40)
            until(b"Resize terminal to continue")
            assert p.poll() is None
            # A key typed while the menu is invisible must not select Exit.
            os.write(master, b"\t")
            until(b"Resize terminal to continue")
            resize(97, 166)
            until(b"Arrow keys")
            resize(30, 100)
            until(b"Arrow keys")
        p.send_signal(signal.SIGINT)
        until(b"Do you wish to save")
        if not os.environ.get("WHP_TEST_PDCURSES"):
            resize(8, 40)
            until(b"Resize terminal to continue")
            assert p.poll() is None
            resize(30, 100)
            until(b"Do you wish to save")
        os.write(master, b"\x1b\x1b")
        until(b"Arrow keys")
        p.send_signal(signal.SIGINT)
        until(b"Do you wish to save")
        os.write(master, b"n")
        # Drain the terminal while curses restores the screen/modes.
        # A PTY has a finite output buffer, especially on macOS.
        data = bytearray()
        deadline = time.monotonic() + 10
        while p.poll() is None and time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                try:
                    data.extend(os.read(master, 4096))
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
        assert p.wait(timeout=2) == 0, bytes(data[-3000:])
        assert config.read_bytes() == b"", "cancel/discard wrote configuration"
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        os.close(master)

    # Closing the terminal is an I/O failure, never an infinite ERR loop
    # or an implicit save. Keep stderr readable after the PTY is gone.
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
    p = subprocess.Popen([str(BINARY), str(ROOT / "src/Kconfig")], cwd=ROOT,
                         stdin=slave, stdout=slave, stderr=subprocess.PIPE, env=env)
    os.close(slave)
    try:
        until(b"Arrow keys")
        os.close(master)
        master = -1
        rc = p.wait(timeout=10)
        error = p.stderr.read()
        assert rc != 0 and b"Terminal disconnected" in error, (rc, error)
        assert config.read_bytes() == b"", "terminal loss wrote configuration"
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        if master >= 0:
            os.close(master)
print("SeaBIOS menuconfig: geometry, input, signal, cancel and disconnect passed")
