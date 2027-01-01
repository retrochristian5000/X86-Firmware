# SPDX-License-Identifier: LGPL-3.0-or-later
"""Check SDK discovery, platform separation, explicit choices and identity."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

resolver = Path(__file__).with_name("resolve-host-sdk.py")
with TemporaryDirectory() as work:
    root = Path(work).resolve()

    def sdk(name, canonical):
        p = root / name
        (p / "usr/include").mkdir(parents=True)
        (p / "usr/lib").mkdir(parents=True)
        (p / "usr/include/stdio.h").touch()
        (p / "usr/lib/libSystem.tbd").touch()
        (p / "SDKSettings.json").write_text(json.dumps({"CanonicalName": canonical}))
        return p

    mac = sdk("SDK With Spaces", "macosx26.2")
    other = sdk("iPhoneOS.sdk", "iphoneos26.2")
    tools = root / "tools"
    tools.mkdir()
    xcrun = tools / "xcrun"
    xcrun.write_text('#!/bin/sh\n[ "$1" = --sdk ] && [ "$3" = --show-sdk-path ] || exit 4\nprintf "%s\\n" "$TEST_SDK"\n')
    xcrun.chmod(0o755)
    env = dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"], TEST_SDK=str(mac))
    env.pop("SDKROOT", None)
    env.pop("WHP_HOST_SYSROOT", None)

    def run(*args, good=True, **changes):
        e = dict(env, **changes)
        p = subprocess.run([sys.executable, str(resolver), *args], env=e, text=True, capture_output=True)
        assert (p.returncode == 0) == good, (args, changes, p)
        return p.stdout.strip()

    assert run() == str(mac)
    assert run(SDKROOT="macosx26.2") == str(mac)
    assert run(SDKROOT=str(mac)) == str(mac)
    alias = root / "SDK Alias"
    alias.symlink_to(mac, target_is_directory=True)
    assert run(SDKROOT=str(alias)) == str(mac)
    assert run(WHP_HOST_SYSROOT=str(mac), SDKROOT=str(other)) == str(mac)
    run(good=False, SDKROOT=str(other))
    run(good=False, WHP_HOST_SYSROOT=str(other), SDKROOT=str(mac))
    run(good=False, SDKROOT=str(root / "missing"))
    run(good=False, WHP_HOST_SYSROOT="")
    original = run("--identity", str(mac))
    (mac / "SDKSettings.json").write_text(json.dumps({"CanonicalName": "macosx26.3"}))
    assert original != run("--identity", str(mac))
    (mac / "usr/lib/libSystem.tbd").unlink()
    run(good=False, SDKROOT=str(mac))
    print("11 native SDK provider, path, platform and identity checks passed")

if "--real" in sys.argv:
    # Exercise Apple SDK discovery against the actual runner, not the fixture.
    env = dict(os.environ)
    env.pop("SDKROOT", None)
    env.pop("WHP_HOST_SYSROOT", None)
    sdk = subprocess.check_output([sys.executable, str(resolver)], text=True, env=env).strip()
    env["SDKROOT"] = sdk
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for cc, suffix, code in (
            ("clang", ".c", "#include <stdio.h>\nint main(void){return puts(\"sdk\")<0;}\n"),
            ("clang++", ".cc", "#include <vector>\nint main(){std::vector<int> v{2};return v[0]-2;}\n"),
        ):
            src = tmp / ("probe" + suffix)
            exe = tmp / "probe"
            src.write_text(code)
            subprocess.run([cc, str(src), "-o", str(exe)], check=True, env=env)
            subprocess.run([str(exe)], check=True)
    print("Actual macOS SDK C and C++ compile, link and run passed")

