#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the pinned GNU Bash fork for native firmware build tools."""
import hashlib
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CONFIGURE_ARGS = (
    "--enable-array-variables", "--enable-cond-command", "--enable-cond-regexp",
    "--enable-dparen-arithmetic", "--enable-arith-for-command",
    "--enable-process-substitution", "--without-bash-malloc", "--disable-nls",
    "--disable-readline", "--disable-history", "--disable-bang-history",
    "--disable-progcomp", "--disable-debugger", "--disable-function-import",
)


def output(args, env=None):
    return subprocess.check_output(list(map(str, args)), env=env, text=True).strip()


def run(args, env=None, cwd=None):
    subprocess.run(list(map(str, args)), env=env, cwd=cwd, stdout=sys.stderr,
                   stderr=sys.stderr, check=True)


def clean_environment():
    env = os.environ.copy()
    for name in ("BASH_ENV", "ENV", "POSIXLY_CORRECT", "SHELLOPTS", "BASHOPTS",
                 "CONFIG_SHELL", "SHELL", "MAKEFLAGS", "MFLAGS", "CC", "CXX",
                 "CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "LD", "AS",
                 "AR", "NM", "RANLIB", "OBJCOPY", "STRIP"):
        env.pop(name, None)
    return env


def build(destination):
    env = clean_environment()
    git = output([ROOT / "seeds/git.sh", "--print-seed"], env)
    seed = output([ROOT / "seeds/bash.sh", "--print-seed"], env)
    path = "toolchains/bash"
    src = ROOT / path
    pin = output([git, "-C", ROOT, "rev-parse", "--verify", "HEAD:" + path], env)
    if output([git, "-C", ROOT, "ls-files", "--stage", "--", path], env) != (
        f"160000 {pin} 0\t{path}"
    ):
        raise RuntimeError("missing or staged Bash gitlink")
    if src.is_symlink():
        raise RuntimeError("symlinked Bash checkout")
    policy = env.get("HOST_BASH_SOURCE_AUTO_INIT", "1")
    if policy not in ("0", "1"):
        raise RuntimeError("HOST_BASH_SOURCE_AUTO_INIT must be 0 or 1")
    if not (src / ".git").exists():
        if policy != "1":
            raise RuntimeError("initialize the pinned Bash checkout for offline builds")
        run([git, "-C", ROOT, "submodule", "update", "--init", "--checkout", "--", path], env)
    if Path(output([git, "-C", src, "rev-parse", "--show-toplevel"], env)).resolve() != src.resolve():
        raise RuntimeError("Bash is not its own checkout")
    if output([git, "-C", src, "rev-parse", "HEAD"], env) != pin:
        raise RuntimeError("Bash checkout differs from committed pin; run ./build.sh update")
    if output([git, "-C", src, "status", "--porcelain", "--untracked-files=all"], env):
        raise RuntimeError("Bash checkout has local changes")
    cc = shutil.which(env.get("HOST_LLVM_SEED_CC", "cc"))
    cxx = shutil.which(env.get("HOST_LLVM_SEED_CXX", "c++"))
    make = shutil.which(env.get("MAKE", "make"))
    if not cc or not cxx or not make or not output([make, "--version"], env).startswith("GNU Make "):
        raise RuntimeError("native C/C++ compiler and GNU Make seeds are required")
    jobs = env.get("HOST_BASH_JOBS", "2")
    if not jobs.isdigit() or not 1 <= int(jobs) <= 2147483647:
        raise RuntimeError("HOST_BASH_JOBS must be positive")

    os_name, machine = platform.system(), platform.machine()
    arch = env.get("GRUB_HOST_ARCH") or machine
    sdk_identity, triplet, flags = "", "", []
    if os_name == "Darwin":
        if not env.get("GRUB_HOST_ARCH") and output([cc, "-dumpmachine"], env).startswith("arm64e-"):
            arch = "arm64e"
        if arch not in {"arm64", "arm64e", "x86_64"} or (
            machine == "x86_64" and arch != "x86_64") or (
            machine in {"arm64", "arm64e", "aarch64"} and arch == "x86_64"):
            raise RuntimeError("requested Bash host ABI is not native")
        sdk = output([sys.executable, ROOT / "scripts/resolve-host-sdk.py"], env)
        env["SDKROOT"] = sdk
        sdk_identity = output([sys.executable, ROOT / "scripts/resolve-host-sdk.py",
                               "--identity", sdk], env)
        flags = ["-arch", arch, "-isysroot", sdk]
        triplet = ("aarch64" if arch == "arm64" else arch) + "-apple-darwin" + platform.release()
    elif arch != machine:
        raise RuntimeError("requested Bash host architecture is not native")

    destination.mkdir(parents=True, exist_ok=True)
    linker = Path(output([ROOT / "seeds/ld.sh", "--cc", cc, "--cxx", cxx,
                          "--arch", arch, "--prepare", destination / "native-linker"], env))
    ldflags = flags + ["-B" + str(linker.parent) + "/"]
    identity = repr((1, pin, os_name, machine, arch, triplet, sdk_identity,
                     env.get("MACOSX_DEPLOYMENT_TARGET", ""), cc, output([cc, "--version"], env),
                     make, output([make, "--version"], env), seed, output([seed, "--version"], env),
                     str(linker), CONFIGURE_ARGS)) + "\n"
    key = hashlib.sha256(identity.encode()).hexdigest()
    prefix = destination / (pin + "-" + key)
    binary = prefix / "bin/bash"
    marker = prefix / ".whp-bash-bootstrap"

    def usable(candidate):
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            return False
        try:
            output([ROOT / "seeds/bash.sh", "--print-bash"],
                   dict(env, SEABIOS_BUILD_BASH=str(candidate)))
            if triplet:
                if output(["lipo", "-archs", candidate], env) != arch:
                    return False
                if output([candidate, "--noprofile", "--norc", "-c",
                           'printf "%s" "$MACHTYPE"'], env) != triplet:
                    return False
            return True
        except (OSError, subprocess.CalledProcessError):
            return False

    # Reuse QEMU's already-validated shell only when its recorded fork
    # commit exactly matches this gitlink and the native execution test passes.
    inherited = env.get("WHP_BUILD_BASH", "")
    if inherited:
        candidate = Path(inherited)
        record = candidate.parent.parent / ".whp-bash-bootstrap"
        if record.is_file() and f"BASH_GIT_COMMIT={pin}" in record.read_text().splitlines() and usable(candidate):
            return candidate
    if marker.is_file() and marker.read_text() == identity and usable(binary):
        return binary
    env.update(CC=cc, CC_FOR_BUILD=cc, CFLAGS=shlex.join(["-O2", *flags]),
               LDFLAGS=shlex.join(ldflags), CONFIG_SHELL=seed, SHELL=seed, MAKE=make)
    with tempfile.TemporaryDirectory(prefix="seabios-host-bash-") as directory:
        work = Path(directory)
        source, obj, archive = work / "source", work / "build", work / "bash.tar"
        source.mkdir()
        obj.mkdir()
        run([git, "-C", src, "archive", "--format=tar", "-o", archive, pin], env)
        run(["tar", "-xf", archive, "-C", source], env)
        configure = [seed, source / "configure", "--prefix=" + str(prefix)]
        if triplet:
            if output([seed, source / "support/config.sub", triplet], env) != triplet:
                raise RuntimeError("Bash config.sub changed the native ABI triple")
            configure += ["--host=" + triplet, "--build=" + triplet]
        run([*configure, *CONFIGURE_ARGS], env, obj)
        run([make, "-j", jobs, "SHELL=" + seed, "bash"], env, obj)
        if not usable(obj / "bash"):
            raise RuntimeError("source-built Bash failed native execution or ABI validation")
        binary.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=binary.parent, delete=False) as temp:
            staged = Path(temp.name)
        try:
            shutil.copy2(obj / "bash", staged)
            os.replace(staged, binary)
        finally:
            staged.unlink(missing_ok=True)
        marker.write_text(identity)
    return binary


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise RuntimeError("usage: build-host-bash.py OUTPUT_DIRECTORY")
        print(build(Path(sys.argv[1]).expanduser().resolve()))
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit("Host Bash: " + str(error))
