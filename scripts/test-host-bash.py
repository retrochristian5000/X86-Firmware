#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise exact Bash gitlink, native source-stage routing and cache."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class HostBashTest(unittest.TestCase):
    def test_source_bootstrap_and_handoff(self):
        with tempfile.TemporaryDirectory(prefix="seabios-bash-test-") as tmp:
            base = Path(tmp)
            firmware = base / "firmware"
            source = firmware / "toolchains/bash"
            source.mkdir(parents=True)
            for path in ("scripts/build-host-bash.py", "scripts/route-host-bash.py", "scripts/host-sdk.bash",
                         "scripts/resolve-host-sdk.py", "seeds/bash.sh",
                         "seeds/git.sh", "seeds/ld.sh", "seeds/ld.py", "build.sh"):
                target = firmware / path
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / path, target)
            (firmware / "src").mkdir()
            (firmware / "src/Kconfig").touch()
            (firmware / "Makefile").touch()
            seed = shutil.which("bash")
            log = base / "configure.log"
            env = dict(os.environ, TEST_BASH=seed, TEST_LOG=str(log),
                       SEABIOS_AUTO_PULL="0", HOST_BASH_SOURCE_AUTO_INIT="0")
            for name in ("SEABIOS_BUILD_BASH", "WHP_BUILD_BASH", "GRUB_HOST_ARCH",
                         "WHP_BASH_SEED", "WHP_BASH_BOOTSTRAP_SEED", "CONFIG_SHELL",
                         "SEABIOS_LD_SEED", "MAKE"):
                env.pop(name, None)

            configure = source / "configure"
            configure.write_text("""#!/bin/sh
set -eu
test -x "$CONFIG_SHELL"
test -z "${LD-}"
printf '%s\\n' "$*" >> "$TEST_LOG"
cat > Makefile <<'MAKEFILE'
bash:
	cp "$$TEST_BASH" bash
	chmod +x bash
MAKEFILE
""")
            configure.chmod(0o755)

            def git(cwd, *args):
                return subprocess.check_output(["git", "-C", str(cwd),
                    "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                    *args], text=True).strip()
            git(source, "init", "-q")
            git(source, "add", ".")
            git(source, "commit", "-qm", "source")
            pin = git(source, "rev-parse", "HEAD")
            # The actual host-LLVM shell must be the result of the mocked
            # source build, not the seed that launched the bootstrap.
            follow = firmware / "scripts/build-host-llvm.bash"
            follow.write_text("""#!/usr/bin/env bash
set -eu
[[ "$BASH" == "$SEABIOS_BUILD_BASH" && "$WHP_BUILD_BASH" == "$BASH" ]]
[[ "$CONFIG_SHELL" == "$BASH" && "$(command -v bash)" == "$BASH" ]]
printf '%s\\n' "$BASH"
""")
            follow.chmod(0o755)
            git(firmware, "init", "-q")
            git(firmware, "add", "scripts", "seeds", "src", "Makefile", "build.sh")
            git(firmware, "update-index", "--add", "--cacheinfo",
                "160000," + pin + ",toolchains/bash")
            git(firmware, "commit", "-qm", "parent")

            def launch(*args, success=True):
                result = subprocess.run([str(firmware / "build.sh"), *map(str, args)],
                    cwd=firmware, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, success, result.stderr)
                return result

            output = base / "output"
            shell = launch("host-bash", output / "host-bash").stdout.strip()
            self.assertTrue(Path(shell).is_file())
            self.assertNotEqual(shell, seed)
            self.assertIn("--disable-nls", log.read_text())
            self.assertIn("--without-bash-malloc", log.read_text())
            self.assertEqual(launch("host-bash", output / "host-bash").stdout.strip(), shell)
            self.assertEqual(launch("host-llvm", output).stdout.strip(), shell)
            self.assertEqual(len(log.read_text().splitlines()), 1)
            git(source, "commit", "--allow-empty", "-qm", "newer")
            refused = launch("host-bash", output / "host-bash", success=False)
            self.assertIn("differs from committed pin", refused.stderr)
            self.assertTrue(Path(shell).is_file())


if __name__ == "__main__":
    unittest.main()
