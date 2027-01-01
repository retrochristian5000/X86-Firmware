#!/usr/bin/env python3
"""Select a matched, link-tested host curses header/library pair."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

PROBE = """#include <stdbool.h>
#include CURSES_LOC
#if defined(PDCURSES) && !defined(__PDCURSESMOD__)
#error The terminal frontend needs the PDCursesMod VT port, not a GUI/console port
#endif
int main(void)
{
#ifdef PDCURSES
    PDC_VERSION version;
    PDC_get_version(&version);
    if (version.port != PDC_PORT_VT || version.csize != sizeof(chtype))
        return 1;
#endif
    SCREEN *s = newterm(0, stdout, stdin);
    if (!s) return 1;
    set_term(s);
#ifndef PDCURSES
    (void)tigetstr("acsc");
#endif
    keypad(stdscr, TRUE);
    (void)wgetch(stdscr);
    endwin();
    delscreen(s);
    return KEY_ENTER == 0;
}
"""


def run(argv, capture=False, source=None):
    try:
        r = subprocess.run(argv, input=source, text=True,
                           stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        return None
    if r.returncode < 0 or r.returncode in (130, 143):
        raise SystemExit(128 - r.returncode if r.returncode < 0 else r.returncode)
    if r.returncode:
        return None
    return r.stdout if capture else True


def pkg_flags(pkgconfig, name, option):
    if not pkgconfig:
        return None
    value = run([*pkgconfig, option, name], capture=True)
    if value is None:
        return None
    try:
        return shlex.split(value)
    except ValueError:
        return None


def select(compiler, link, pkgconfig, override, temp):
    def probe(cflags, libs, header):
        flags = [*cflags, '-DCURSES_LOC=<' + header + '>']
        executable = str(Path(temp) / "curses-probe")
        try:
            os.unlink(executable)
        except FileNotFoundError:
            pass
        result = run([*compiler, *flags, "-x", "c", "-", "-x", "none",
                      *link, *libs, "-o", executable], source=PROBE)
        if result and Path(executable).is_file():
            return flags, libs
        return None

    # A package advertises headers and libraries as a PAIR. A stale keg or
    # wrong-architecture package is not proof that either can be used.
    candidates = []
    if override is not None:
        cflags, libs = override
        candidates.append((cflags, libs, ("curses.h", "ncurses.h")))
    else:
        for package in ("ncursesw", "ncurses"):
            cflags = pkg_flags(pkgconfig, package, "--cflags")
            libs = pkg_flags(pkgconfig, package, "--libs")
            if cflags is not None and libs:
                candidates.append((cflags, libs, ("curses.h", "ncurses.h")))
        # Apple's SDK supplies .tbd stubs, not necessarily a .dylib visible
        # to -print-file-name. Let the host compiler resolve its active SDK.
        for lib in ("ncurses", "ncursesw", "curses"):
            candidates.append(([], ["-l" + lib],
                               ("curses.h", "ncurses.h",
                                "ncursesw/curses.h", "ncurses/ncurses.h")))
    for cflags, libs, headers in candidates:
        for header in headers:
            result = probe(cflags, libs, header)
            if result:
                return result
    raise SystemExit("SeaBIOS menuconfig: no usable host curses header/library pair. "
                     "Check the macOS SDK or install ncurses; "
                     "set HOST_CURSES_CFLAGS and HOST_CURSES_LIBS for explicit paths.")


def make_value(flags):
    # Preserve shell argument boundaries, including paths with spaces.
    return " ".join(shlex.quote(arg) for arg in flags).replace("$", "$$").replace("#", "\\#")


def main(args):
    # Arguments are already parsed by the Make recipe shell. Delimit tool
    # groups without re-evaluating any package-provided flags as shell code.
    output = Path(args[0])
    pkgconfig = shlex.split(args[1])
    sep = args.index("--link", 2)
    compiler = args[2:sep]
    link = args[sep + 1:]
    override = None
    if "--override" in link:
        at = link.index("--override")
        options = link[at + 1:]
        link = link[:at]
        middle = options.index("--libs")
        override = (options[:middle], options[middle + 1:])
    if not compiler:
        raise SystemExit("SeaBIOS menuconfig: no host compiler specified")
    with tempfile.TemporaryDirectory(prefix="seabios-curses-") as temp:
        cflags, libs = select(compiler, link, pkgconfig, override, temp)
    fingerprint = hashlib.sha256(json.dumps([compiler, link, pkgconfig, override]).encode()).hexdigest()
    content = (f"# host curses inputs {fingerprint}\n"
               f"WHP_CURSES_CFLAGS := {make_value(cflags)}\n"
               f"WHP_CURSES_LIBS := {make_value(libs)}\n")
    if not output.exists() or output.read_text() != content:
        output.parent.mkdir(parents=True, exist_ok=True)
        new = output.with_suffix(".new")
        new.write_text(content)
        os.replace(new, output)


if __name__ == "__main__":
    main(sys.argv[1:])
