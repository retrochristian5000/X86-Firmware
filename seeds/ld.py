#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Select a native linker by actual C and C++ driver link/run tests."""
import argparse
import hashlib
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


def execute(command, **kwargs):
    result = subprocess.run(command, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, timeout=30, **kwargs)
    if result.returncode < 0:
        raise RuntimeError(f"{command[0]} terminated by signal {-result.returncode}")
    return result


def resolved(name):
    if not name or "\n" in name or "\r" in name:
        return None
    path = shutil.which(name)
    # Keep the executable's spelling: ld64.lld and ld.lld can share an
    # implementation but use the invocation name to choose their format.
    return os.path.abspath(path) if path else None


def candidates(cc):
    if sys.platform == "darwin":
        xcrun = shutil.which("xcrun")
        if xcrun:
            result = execute([xcrun, "--sdk", "macosx", "--find", "ld"])
            if result.returncode == 0:
                yield result.stdout.strip()
    result = execute([cc, "-print-prog-name=ld"])
    if result.returncode == 0:
        yield result.stdout.strip()
    names = ("ld", "ld64.lld") if sys.platform == "darwin" else (
        "ld", "ld.lld", "ld.bfd", "ld.gold", "mold")
    for directory in os.get_exec_path():
        for name in names:
            yield os.path.join(directory or ".", name)
    if sys.platform == "darwin":
        for prefix in (os.environ.get("HOMEBREW_PREFIX"), "/opt/homebrew", "/usr/local"):
            if prefix:
                yield os.path.join(prefix, "opt/llvm/bin/ld64.lld")
        yield "/usr/bin/ld"


def wrapper_text(path, marker=None):
    record = ("printf '%s\\n' used > " + shlex.quote(str(marker)) + "\n"
              if marker else "")
    return "#!/bin/sh\nset -eu\n" + record + "exec " + shlex.quote(path) + ' "$@"\n'


def probe(path, cc, cxx, arch):
    with tempfile.TemporaryDirectory(prefix="seabios-native-ld-") as directory:
        work = Path(directory)
        wrapper = work / "ld"
        marker = work / "used"
        wrapper.write_text(wrapper_text(path, marker))
        wrapper.chmod(0o755)
        flags = ["-B" + directory + "/"]
        if sys.platform == "darwin":
            if arch:
                flags += ["-arch", arch]
            if os.environ.get("SDKROOT"):
                flags += ["-isysroot", os.environ["SDKROOT"]]
        for compiler, suffix, program in (
            (cc, "c", "#include <stdio.h>\nint main(void) { return puts(\"native ld\") < 0; }\n"),
            (cxx, "cc", "#include <vector>\nint main() { std::vector<int> v(1, 7); return v[0] != 7; }\n"),
        ):
            source, output = work / ("probe." + suffix), work / ("probe-" + suffix)
            source.write_text(program)
            marker.unlink(missing_ok=True)
            result = execute([compiler, *flags, str(source), "-o", str(output)])
            if result.returncode or not marker.is_file() or not output.is_file():
                return False
            if sys.platform == "darwin" and arch:
                slice_result = execute(["lipo", "-archs", str(output)])
                if slice_result.returncode or slice_result.stdout.strip() != arch:
                    return False
            if execute([str(output)]).returncode:
                return False
        return True


def publish(path, directory):
    # Include the actual provider identity, not just the filename. The
    # stable wrapper also preserves the linker's original invocation name.
    stat = os.stat(path)
    key = hashlib.sha256(repr((path, os.path.realpath(path), stat.st_dev,
                              stat.st_ino, stat.st_size, stat.st_mtime_ns,
                              stat.st_ctime_ns, wrapper_text(path))).encode()).hexdigest()
    parent = Path(directory).resolve() / key
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / "ld"
    def write_if_changed(destination, content, mode):
        if destination.is_file() and destination.read_text() == content and (
            destination.stat().st_mode & 0o777) == mode:
            return
        with tempfile.NamedTemporaryFile(mode="w", dir=parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        try:
            temporary.chmod(mode)
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
    write_if_changed(target, wrapper_text(path), 0o755)
    write_if_changed(parent / "provider.path", path + "\n", 0o644)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default=os.environ.get("HOST_LLVM_SEED_CC", "cc"))
    parser.add_argument("--cxx", default=os.environ.get("HOST_LLVM_SEED_CXX", "c++"))
    parser.add_argument("--arch", default="")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--print-seed", action="store_true")
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--prepare", metavar="DIRECTORY")
    args = parser.parse_args()
    cc, cxx = resolved(args.cc), resolved(args.cxx)
    if not cc or not cxx:
        parser.error("native C and C++ compiler seeds are required")
    explicit = "SEABIOS_LD_SEED" in os.environ
    requested = [os.environ["SEABIOS_LD_SEED"]] if explicit else candidates(cc)
    seen = set()
    for name in requested:
        path = resolved(name)
        if not path or path in seen:
            continue
        seen.add(path)
        try:
            if not probe(path, cc, cxx, args.arch):
                continue
        except (OSError, subprocess.TimeoutExpired):
            continue
        if args.prepare:
            print(publish(path, args.prepare))
        elif args.check:
            print("SeaBIOS native linker seed:", path)
        else:
            print(path)
        return
    parser.error("explicit SEABIOS_LD_SEED is unusable" if explicit else
                 "no native linker passed C/C++ link and execution; set SEABIOS_LD_SEED")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as error:
        sys.exit(f"SeaBIOS native linker: {error}")
