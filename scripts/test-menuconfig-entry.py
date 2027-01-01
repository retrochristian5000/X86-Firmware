#!/usr/bin/env python3
"""Verify portable Kconfig entry points using the actual recursive make."""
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
native = "--interactive" in sys.argv[1:]
launcher = "--launcher" in sys.argv[1:]
make = shlex.split(os.environ.get("MAKE", "make"))
with tempfile.TemporaryDirectory(prefix="seabios-config-") as directory:
    work = Path(directory)
    out = work / "out"
    out.mkdir()
    # A stale firmware dependency must not be parsed by a host-only target.
    (out / "stale.d").write_text("$(error firmware dependency was read)\n")
    # Even if a file happens to be named menuconfig, execute the phony goal.
    (out / "menuconfig").touch()
    shell = work / "shell.sh"
    log = work / "shell.log"
    shell.write_text('printf "%s\\n" "$LC_ALL" >> "$SHELL_LOG"\nexec sh "$@"\n')
    env = dict(os.environ, CONFIG_SHELL=f"sh {shell}", SHELL_LOG=str(log),
               LC_ALL="POSIX", TERM="xterm-256color", PKG_CONFIG="false")
    options = [f"OUT={out}/", "CC=false", "LD=false",
               "HOST_EXTRACFLAGS=-DWHP_HOST_CONFIG_TEST=1"]

    def command(mode, *extra):
        if launcher:
            return [str(root / "build.sh"), mode, *options, *extra]
        return [*make, *options, *extra, mode]
    config = work / "test.config"
    relative = os.path.relpath(config, root)
    subprocess.run(command("olddefconfig", f"KCONFIG_CONFIG={relative}"),
                   cwd=root, env=env, check=True)
    assert config.is_file() and "CONFIG_" in config.read_text()
    env_config = work / "env.config"
    subprocess.run(command("olddefconfig"), cwd=root,
                   env=dict(env, KCONFIG_CONFIG=os.path.relpath(env_config, root)),
                   check=True)
    assert env_config.read_bytes() == config.read_bytes()
    assert log.is_file(), "CONFIG_SHELL override was ignored"
    obj = out / "scripts/kconfig/conf.o"
    dep = obj.with_suffix(".d")
    stamp = obj.parent / ".whp-host.mkstamp"
    assert dep.is_file() and "lkc.h" in dep.read_text()
    first = obj.stat().st_mtime_ns
    subprocess.run(command("olddefconfig", f"KCONFIG_CONFIG={relative}"),
                   cwd=root, env=env, check=True)
    assert obj.stat().st_mtime_ns == first, "unchanged host object rebuilt"
    subprocess.run(command("olddefconfig", "HOST_EXTRACFLAGS=-DWHP_HOST_CONFIG_TEST=2",
                            f"KCONFIG_CONFIG={relative}"),
                   cwd=root, env=env, check=True)
    assert "WHP_HOST_CONFIG_TEST=2" in stamp.read_text()
    assert obj.stat().st_mtime_ns != first, "changed host flags not rebuilt"
    if native:
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        p = subprocess.Popen(command("menuconfig", f"KCONFIG_CONFIG={relative}"),
                             cwd=root, env=env, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        data = bytearray()
        sent = answered = False
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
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
                # Wait for the menu, not for compiler output before cbreak.
                if not sent and b"Arrow keys" in data:
                    os.write(master, b"\t\r")
                    sent = True
                if sent and not answered and b"Do you wish to save" in data:
                    os.write(master, b"n")
                    answered = True
                if p.poll() is not None:
                    break
            assert p.wait(timeout=2) == 0 and b"End of the configuration" in data, bytes(data[-3000:])
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            os.close(master)
        assert "POSIX" in log.read_text().splitlines(), "interactive locale was forced to C"
    print("SeaBIOS host-only make entry, config paths, shell and cache checks passed")
