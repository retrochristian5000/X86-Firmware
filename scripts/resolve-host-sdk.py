#!/usr/bin/env python3
# Native macOS SDK selection only. Never treat an iOS or firmware SDK as host.
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys


def validate(path):
    root = Path(path).resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"SDK is not a directory: {root}")
    for name in ("SDKSettings.json", "SDKSettings.plist"):
        settings = root / name
        if settings.is_file():
            data = settings.read_bytes()
            info = json.loads(data) if name.endswith(".json") else plistlib.loads(data)
            canonical = info.get("CanonicalName", "")
            if not re.fullmatch(r"macosx(?:[0-9]+(?:\.[0-9]+)*)?", canonical):
                raise ValueError(f"not a macOS host SDK: {root} ({canonical})")
            break
    else:
        raise ValueError(f"missing Apple SDK metadata: {root}")
    for name in ("usr/include/stdio.h", "usr/lib/libSystem.tbd"):
        if not (root / name).is_file():
            raise ValueError(f"incomplete macOS SDK: {root / name} missing")
    return root, hashlib.sha256(data).hexdigest()


def resolve():
    override = os.environ.get("WHP_HOST_SYSROOT")
    candidate = override if override is not None else os.environ.get("SDKROOT", "")
    # SDKROOT can be a named SDK. A missing or empty ambient value requests
    # the active macOS SDK, rather than an arbitrary directory or target SDK.
    if override is not None and not override:
        raise ValueError("WHP_HOST_SYSROOT must name a macOS SDK")
    if not candidate or re.fullmatch(r"macosx(?:[0-9]+(?:\.[0-9]+)*)?", candidate):
        candidate = subprocess.check_output(
            ["xcrun", "--sdk", candidate or "macosx", "--show-sdk-path"], text=True
        ).rstrip("\n")
        if not candidate:
            raise ValueError("xcrun returned no macOS SDK path")
    return validate(candidate)


try:
    if len(sys.argv) == 3 and sys.argv[1] == "--identity":
        print(validate(sys.argv[2])[1])
    elif len(sys.argv) == 1:
        print(resolve()[0])
    else:
        raise ValueError("usage: resolve-host-sdk.py [--identity SDK_PATH]")
except (OSError, ValueError, subprocess.SubprocessError, plistlib.InvalidFileException) as error:
    sys.exit(f"macOS host sysroot: {error}; select a complete macOS SDK using WHP_HOST_SYSROOT or xcode-select")
