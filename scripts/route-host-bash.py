#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Expose only the chosen Bash, never every executable beside it."""
import hashlib
from pathlib import Path
import sys

directory, shell = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).absolute()
if shell.name == "bash" and set(p.name for p in shell.parent.iterdir()) == {"bash"}:
    print(shell.parent)
else:
    key = hashlib.sha256(str(shell).encode()).hexdigest()
    route = directory / "shell-route" / key
    route.mkdir(parents=True, exist_ok=True)
    link = route / "bash"
    try:
        link.symlink_to(shell)
    except FileExistsError:
        if not link.is_symlink() or link.readlink() != shell:
            sys.exit("Conflicting Bash route: " + str(link))
    print(route)
