#!/usr/bin/env python3
"""Compare two real host compilers under identical curses inputs."""
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
compilers = [shlex.split(value) for value in sys.argv[1:]]
if len(compilers) != 2 or any(not compiler for compiler in compilers):
    raise SystemExit("Usage: test-menuconfig-compiler-parity.py GCC CLANG")

for compiler, clang in zip(compilers, (False, True)):
    macros = subprocess.check_output([*compiler, "-dM", "-E", "-x", "c", "-"],
                                     input=b"")
    if (b"#define __GNUC__ " not in macros or
            (b"#define __clang__ " in macros) != clang):
        raise SystemExit(f"Expected {'Clang' if clang else 'GCC'}, got {compiler}")
    print(subprocess.check_output([*compiler, "--version"], text=True).splitlines()[0],
          flush=True)

make = shlex.split(os.environ.get("MAKE", "make"))
with tempfile.TemporaryDirectory(prefix="seabios-compiler-parity-") as tmp:
    work = Path(tmp)
    out = work / "out"
    out.mkdir()
    config = work / "config"
    options = [f"OUT={out}/", f"KCONFIG_CONFIG={config}", "CC=false",
               "HOSTCFLAGS=-O2"]
    reference_flags = None
    reference_config = None
    reference_cells = None

    for index, compiler in enumerate(compilers):
        env = dict(os.environ, HOSTCC=shlex.join(compiler))
        env.pop("WHP_RENDER_SNAPSHOT", None)
        # Use the same output directory to expose a stale host compiler
        # object after a handoff, rather than only testing clean builds.
        for goal in ("olddefconfig", "menuconfig-build"):
            subprocess.run([*make, *options, goal], cwd=root, env=env, check=True)
        kconfig = out / "scripts/kconfig"
        marker = (kconfig / "mconf.whp-command").read_text()
        assert f"HOSTCC={env['HOSTCC']}\n" in marker
        assert (kconfig / "lxdialog/util.o.whp-command").read_text().startswith(
            f"HOSTCC={env['HOSTCC']}\n")
        flags = kconfig / ".whp-curses.mk"
        pair = tuple(line for line in flags.read_text().splitlines()
                     if line.startswith("WHP_CURSES_"))
        current = config.read_bytes()
        if reference_flags is None:
            reference_flags, reference_config = pair, current
        else:
            assert pair == reference_flags, "Compiler selection changed curses provider"
            assert current == reference_config, "Compiler changed config defaults"
        subprocess.run([sys.executable, str(root / "scripts/test-menuconfig-terminal.py"),
                        str(kconfig / "mconf"), str(config)],
                       cwd=root, env=env, check=True)

        for optimization in ("-O0", "-O2"):
            snapshots = work / f"cells-{index}-{optimization}"
            snapshots.mkdir()
            subprocess.run([sys.executable, str(root / "scripts/test-menuconfig-render.py"),
                            str(flags)], cwd=root,
                           env=dict(env, WHP_RENDER_CFLAGS=optimization,
                                    WHP_RENDER_SNAPSHOT_DIR=str(snapshots)), check=True)
            cells = {file.name: file.read_bytes()
                     for file in sorted(snapshots.glob("*.cells"))}
            assert cells and all(b"checklist " in data for data in cells.values())
            if reference_cells is None:
                reference_cells = cells
            else:
                assert cells.keys() == reference_cells.keys()
                for name, data in cells.items():
                    assert data == reference_cells[name], (
                        f"Different screen cells for {compiler} {optimization}: {name}")
            print(f"Matched {len(cells)} cell snapshots: {compiler} {optimization}",
                  flush=True)
    print("GCC and Clang menuconfig provider, defaults and screen-cell parity passed")
