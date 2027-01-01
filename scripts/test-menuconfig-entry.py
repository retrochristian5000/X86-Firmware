#!/usr/bin/env python3
"""Verify portable Kconfig entry points using the actual recursive make."""
import errno
import fcntl
import json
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
    # Record actual compiler actions rather than relying on filesystem
    # timestamp granularity. Keep the real selected host compiler.
    compiler = work / "compiler.py"
    compiler_log = work / "compiler.log"
    compiler.write_text(r"""import json, os, sys
args = sys.argv[1:]
if args == ["--version"] and os.environ.get("WHP_TEST_COMPILER_ID"):
    print(os.environ["WHP_TEST_COMPILER_ID"])
    sys.exit(0)
if "-o" in args:
    output = args[args.index("-o") + 1]
    name = os.path.basename(output)
    kind = "compile" if "-c" in args else "link"
    if name in ("conf.o", "zconf.tab.o", "conf"):
        with open(os.environ["WHP_TEST_COMPILER_LOG"], "a") as f:
            f.write(json.dumps([kind, name, args]) + "\n")
        if os.environ.get("WHP_TEST_FAIL") == kind:
            sys.exit(72)
cmd = json.loads(os.environ["WHP_REAL_HOSTCC"])
os.execvp(cmd[0], cmd + args)
""")
    env["WHP_REAL_HOSTCC"] = json.dumps(shlex.split(env.get("HOSTCC", "cc")))
    env["WHP_TEST_COMPILER_LOG"] = str(compiler_log)
    env["HOSTCC"] = f"{shlex.quote(sys.executable)} {shlex.quote(str(compiler))}"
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
    exe = obj.parent / "conf"
    obj_key = obj.with_name(obj.name + ".whp-command")
    exe_key = exe.with_name(exe.name + ".whp-command")

    def actions():
        return [json.loads(line) for line in compiler_log.read_text().splitlines()]

    def run(extra=(), changes=None, success=True):
        compiler_log.write_text("")
        p = subprocess.run(command("olddefconfig", *extra,
                                   f"KCONFIG_CONFIG={relative}"),
                           cwd=root, env=dict(env, **(changes or {})),
                           capture_output=True, text=True)
        assert (p.returncode == 0) == success, p.stdout + p.stderr
        return actions()

    first = obj.stat().st_mtime_ns
    assert run() == [], "unchanged host compiler invoked"
    assert obj.stat().st_mtime_ns == first, "unchanged host object rebuilt"

    # Equal, second-resolution cached file times model Apple GNU Make 3.81.
    second = int(time.time())
    for file in (obj, obj.parent / "zconf.tab.o", exe, stamp):
        os.utime(file, (second, second))
    flags = ("HOST_EXTRACFLAGS=-DWHP_HOST_CONFIG_TEST=2",)
    rebuilt = run(flags)
    assert ("compile", "conf.o") in [tuple(a[:2]) for a in rebuilt]
    assert ("link", "conf") in [tuple(a[:2]) for a in rebuilt]
    assert "WHP_HOST_CONFIG_TEST=2" in stamp.read_text()
    assert "WHP_HOST_CONFIG_TEST=2" in obj_key.read_text()
    assert run(flags) == [], "stable flags rebuilt the host tools"

    # A failed compile must not mark the requested configuration as valid.
    failed_flags = ("HOST_EXTRACFLAGS=-DWHP_HOST_CONFIG_TEST=3",)
    run(failed_flags, {"WHP_TEST_FAIL": "compile"}, success=False)
    assert not obj_key.exists()
    assert ("compile", "conf.o") in [tuple(a[:2]) for a in run(failed_flags)]

    # Link-only flags must trigger a link without recompiling objects.
    link_flags = (*failed_flags, "HOSTLDFLAGS=-g")
    run(link_flags, {"WHP_TEST_FAIL": "link"}, success=False)
    assert not exe_key.exists()
    retried = run(link_flags)
    assert [a[:2] for a in retried] == [["link", "conf"]]
    assert "-g" in retried[0][2]
    assert run(link_flags) == []

    # The compiler can change in place without changing its command name.
    changed = run(link_flags, {"WHP_TEST_COMPILER_ID": "replacement compiler"})
    assert ("compile", "conf.o") in [tuple(a[:2]) for a in changed]
    assert ("link", "conf") in [tuple(a[:2]) for a in changed]

    # Driver-wide flags must reach the link, not only the compile/probe.
    with_cflags = run((*link_flags, "HOSTCFLAGS=-O1"),
                      {"WHP_TEST_COMPILER_ID": "replacement compiler"})
    assert any(a[:2] == ["link", "conf"] and "-O1" in a[2] for a in with_cflags)
    if native:
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 97, 166, 0, 0))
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
        # Test the public diagnostic entry point through make and build.sh.
        original = config.read_bytes()
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 97, 166, 0, 0))
        for utf8 in ("en_US.UTF-8", "C.UTF-8", "UTF-8"):
            try:
                locale.setlocale(locale.LC_CTYPE, utf8)
                break
            except locale.Error:
                continue
        else:
            raise RuntimeError("No UTF-8 locale for diagnostic test")
        p = subprocess.Popen(command("menuconfig-diagnose", f"KCONFIG_CONFIG={relative}"),
                             cwd=root, env=dict(env, LC_ALL=utf8, TERM_PROGRAM_VERSION="WHP-test"),
                             stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        data = bytearray()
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
                if p.poll() is not None:
                    break
            assert p.wait(timeout=2) == 0 and b"SeaBIOS menuconfig diagnostics" in data, bytes(data[-2000:])
            assert b"Terminal: 97 rows x 166 columns" in data, bytes(data[-2000:])
            assert b"LC_CTYPE: C\r\n" not in data and b"LC_CTYPE: POSIX" not in data, bytes(data[-2000:])
            assert b"U+754C=2" in data, bytes(data[-2000:])
            assert b"TERM_PROGRAM_VERSION: WHP-test" in data
            assert b"NCURSES_NO_UTF8_ACS:" in data
            assert b"Initialized colors:" in data and b"Curses cell advance:" in data
            assert b"Terminfo ACS: frame=complete smacs=yes rmacs=yes" in data
            # A provider that accepted multibyte text must advance two cells
            # for the very character used by text_setup().
            if b"Effective text: multibyte" in data:
                assert b"U+754C=2" in data.split(b"Curses cell advance:", 1)[1]
            assert config.read_bytes() == original
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            os.close(master)
    print("SeaBIOS host-only make entry, config paths, shell and cache checks passed")
