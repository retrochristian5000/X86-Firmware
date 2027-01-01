#!/usr/bin/env python3
"""Exercise the standalone Git seed against real local fetches."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

SEED = Path(__file__).resolve().parents[1] / "seeds/git.sh"


@unittest.skipUnless(shutil.which("git"), "Git required")
class GitSeedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git = shutil.which("git")
        self.env = dict(os.environ)
        for key in ("SEABIOS_GIT_SEED", "GIT", "WHP_GIT_SEED", "HOMEBREW_PREFIX"):
            self.env.pop(key, None)
        self.bad = self.root / "bad"
        self.bad.mkdir()
        # Version-compatible banner alone must not satisfy this role.
        self.write(self.bad / "git", 'case "$1" in --version) echo "git version 99.0";; *) exit 1;; esac')

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n" + content + "\n")
        path.chmod(0o755)
        return path

    def wrapper(self, path):
        return self.write(path, "exec " + shlex.quote(self.git) + ' "$@"')

    def run_seed(self, **env):
        return subprocess.run([str(SEED), "--print-seed"],
                              env=dict(self.env, **env), capture_output=True,
                              text=True, timeout=20)

    def test_real_git(self):
        result = self.run_seed(SEABIOS_GIT_SEED=self.git)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), self.git)

    def test_explicit_path_with_spaces_and_precedence(self):
        selected = self.wrapper(self.root / "explicit provider" / "git-real")
        result = self.run_seed(SEABIOS_GIT_SEED=str(selected), GIT=str(self.bad / "git"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(selected))
        result = self.run_seed(GIT=str(selected))
        self.assertEqual(result.stdout.strip(), str(selected))

    def test_failed_explicit_probe_never_falls_back(self):
        result = self.run_seed(SEABIOS_GIT_SEED=str(self.bad / "git"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("explicit Git seed is unusable", result.stderr)

    def test_broken_path_candidate_does_not_hide_real_git(self):
        good = self.wrapper(self.root / "good" / "git")
        result = self.run_seed(PATH=os.pathsep.join((str(self.bad), str(good.parent), self.env["PATH"])))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(good))

    def test_darwin_keg_before_system_git(self):
        brew = self.root / "custom brew"
        good = self.wrapper(brew / "opt/git/bin/git")
        self.write(self.bad / "uname", "echo Darwin")
        result = self.run_seed(PATH=os.pathsep.join((str(self.bad), "/usr/bin", "/bin")),
                               HOMEBREW_PREFIX=str(brew))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(good))

    def test_interruption_not_misread_as_bad_provider(self):
        bad = self.write(self.root / "interrupted" / "git",
                         'case "$1" in --whp-git-adapter-probe) exit 1;; --version) exit 143;; esac')
        result = self.run_seed(PATH=os.pathsep.join((str(bad.parent), self.env["PATH"])))
        self.assertEqual(result.returncode, 143, result.stderr)


if __name__ == "__main__":
    unittest.main()
