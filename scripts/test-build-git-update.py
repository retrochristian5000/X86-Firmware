#!/usr/bin/env python3
"""Exercise launcher updates against a private local bare Git repository."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("git"), "Git required")
class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.remote = self.work / "remote.git"
        self.source = self.work / "source"
        self.checkout = self.work / "checkout"
        self.log = self.work / "make.log"
        self.make = self.work / "fake-make"
        self.env = dict(os.environ, SEABIOS_AUTO_PULL="1", MAKE=str(self.make),
                        MAKE_LOG=str(self.log), GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file",
                        GIT_CONFIG_GLOBAL=os.devnull)
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            self.env.pop(name, None)
        self.git(self.work, "init", "-q", "--bare", "--initial-branch=main", str(self.remote))
        self.git(self.work, "init", "-q", "--initial-branch=main", str(self.source))
        self.identity(self.source)
        (self.source / "src").mkdir()
        (self.source / "src/Kconfig").write_text("")
        (self.source / "Makefile").write_text("")
        (self.source / ".gitignore").write_text(".config\nignored.txt\n")
        shutil.copy2(ROOT / "build.sh", self.source / "build.sh")
        (self.source / "seeds").mkdir()
        shutil.copy2(ROOT / "seeds/git.sh", self.source / "seeds/git.sh")
        (self.source / "marker").write_text("old\n")
        self.commit(self.source, "initial")
        self.git(self.source, "remote", "add", "origin", str(self.remote))
        self.git(self.source, "push", "-qu", "origin", "main")
        self.git(self.work, "clone", "-q", str(self.remote), str(self.checkout))
        self.identity(self.checkout)
        self.make.write_text("""#!/bin/sh
if [ "$1" = --version ]; then echo 'GNU Make 4.4'; exit 0; fi
printf '%s\\n' "$*" >> "$MAKE_LOG"
cat marker >> "$MAKE_LOG"
""")
        self.make.chmod(0o755)

    def git(self, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args],
                              env=self.env, capture_output=True, text=True,
                              check=True).stdout.strip()

    def identity(self, cwd):
        self.git(cwd, "config", "user.name", "SeaBIOS regression test")
        self.git(cwd, "config", "user.email", "test@example.invalid")

    def commit(self, cwd, message):
        self.git(cwd, "add", "-A")
        self.git(cwd, "commit", "-qm", message)
        return self.git(cwd, "rev-parse", "HEAD")

    def advance(self, *, script=False):
        (self.source / "marker").write_text("new\n")
        if script:
            path = self.source / "build.sh"
            text = path.read_text()
            path.write_text(text.replace('auto_pull "$@"\n',
                                          'auto_pull "$@"\nprintf "new launcher\\n" >> "$MAKE_LOG"\n'))
        head = self.commit(self.source, "upstream change")
        self.git(self.source, "push", "-q", "origin", "main")
        return head

    def run_launcher(self, cwd=None, *args, **env):
        cwd = cwd or self.checkout
        return subprocess.run([str(cwd / "build.sh"), *(args or ("olddefconfig",))],
                              cwd=self.work, env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=15)

    def test_auto_update_reexecutes_updated_launcher(self):
        head = self.advance(script=True)
        config = self.checkout / ".config"
        config.write_text("precious local configuration\n")
        r = self.run_launcher()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), head)
        self.assertEqual(self.log.read_text().count("new launcher"), 1)
        self.assertIn("olddefconfig\nnew\n", self.log.read_text())
        self.assertEqual(config.read_text(), "precious local configuration\n")

    def test_user_can_disable_update(self):
        old = self.git(self.checkout, "rev-parse", "HEAD")
        self.advance()
        r = self.run_launcher(None, "olddefconfig", SEABIOS_AUTO_PULL="0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), old)

    def test_dirty_checkout_preserved(self):
        self.advance()
        (self.checkout / "marker").write_text("local\n")
        r = self.run_launcher()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("skipping automatic update", r.stderr)
        self.assertEqual((self.checkout / "marker").read_text(), "local\n")

    def test_diverged_checkout_stops_before_make(self):
        (self.checkout / "local").write_text("local commit\n")
        old = self.commit(self.checkout, "local change")
        self.advance()
        r = self.run_launcher()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("cannot safely fast-forward", r.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), old)
        self.assertFalse(self.log.exists())

    def test_ignored_collision_stops_before_make(self):
        local = self.checkout / "ignored.txt"
        local.write_text("keep me\n")
        collision = self.source / "ignored.txt"
        collision.write_text("upstream\n")
        self.git(self.source, "add", "-f", "ignored.txt")
        self.commit(self.source, "upstream tracks previously ignored file")
        self.git(self.source, "push", "-q", "origin", "main")
        r = self.run_launcher()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(local.read_text(), "keep me\n")
        self.assertFalse(self.log.exists())

    def test_detached_and_superproject_are_not_advanced(self):
        old = self.git(self.checkout, "rev-parse", "HEAD")
        self.git(self.checkout, "checkout", "-q", "--detach")
        parent = self.work / "parent"
        self.git(self.work, "init", "-q", "--initial-branch=main", str(parent))
        self.identity(parent)
        self.git(parent, "-c", "protocol.file.allow=always", "submodule", "add", "-q",
                 str(self.remote), "firmware")
        self.commit(parent, "pin firmware")
        self.advance()
        for checkout in (self.checkout, parent / "firmware"):
            r = self.run_launcher(checkout, "update")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.git(checkout, "rev-parse", "HEAD"), old)
        self.assertFalse(self.log.exists())

    def test_fetch_failure_stops_before_make(self):
        self.git(self.checkout, "remote", "set-url", "origin", str(self.work / "missing.git"))
        r = self.run_launcher()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Git fetch failed", r.stderr)
        self.assertFalse(self.log.exists())

    def test_missing_upstream_preserves_branch(self):
        self.git(self.checkout, "branch", "--unset-upstream")
        old = self.git(self.checkout, "rev-parse", "HEAD")
        self.advance()
        r = self.run_launcher()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no configured upstream", r.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), old)

    def test_update_refreshes_initialized_gitlinks_but_not_unused_ones(self):
        child = self.work / "grub-origin"
        self.git(self.work, "init", "-q", "--initial-branch=main", str(child))
        self.identity(child)
        (child / "source").write_text("old\n")
        first = self.commit(child, "first")
        for subpath in ("toolchains/grub", "toolchains/sdcc"):
            self.git(self.source, "-c", "protocol.file.allow=always",
                     "submodule", "add", "-q", str(child), subpath)
        self.commit(self.source, "introduce optional toolchains")
        self.git(self.source, "push", "-q", "origin", "main")
        self.assertEqual(self.run_launcher(None, "update").returncode, 0)
        self.git(self.checkout, "-c", "protocol.file.allow=always",
                 "submodule", "update", "--init", "--checkout", "toolchains/grub")
        grub = self.checkout / "toolchains/grub"
        self.assertEqual(self.git(grub, "rev-parse", "HEAD"), first)
        (child / "source").write_text("new\n")
        second = self.commit(child, "second")
        self.git(self.source / "toolchains/grub", "fetch", "origin", "main")
        self.git(self.source / "toolchains/grub", "checkout", "-q", "--detach", second)
        self.commit(self.source, "advance GRUB gitlink")
        self.git(self.source, "push", "-q", "origin", "main")
        result = self.run_launcher(None, "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(grub, "rev-parse", "HEAD"), second, result.stderr)
        self.assertFalse((self.checkout / "toolchains/sdcc/.git").exists())
        # User has already fetched the newer GRUB revision before SeaBIOS
        # pulls the commit recording that revision. The child must not
        # make the otherwise clean parent look dirty forever.
        (child / "source").write_text("third\n")
        third = self.commit(child, "third")
        self.git(grub, "fetch", "origin", "main")
        self.git(grub, "checkout", "-q", "--detach", third)
        self.git(self.source / "toolchains/grub", "fetch", "origin", "main")
        self.git(self.source / "toolchains/grub", "checkout", "-q", "--detach", third)
        parent_third = self.commit(self.source, "record already-fetched GRUB")
        self.git(self.source, "push", "-q", "origin", "main")
        result = self.run_launcher(None, "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), parent_third,
                         result.stderr)
        self.assertEqual(self.git(grub, "rev-parse", "HEAD"), third)
        second = third
        # A staged gitlink is a genuine parent edit and must still block
        # the pull. A dirty child alone, however, is independently protected.
        self.git(self.checkout, "update-index", "--cacheinfo",
                 f"160000,{first},toolchains/grub")
        parent_next = self.advance()
        result = self.run_launcher(None, "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), parent_third)
        self.assertEqual(self.git(self.checkout, "rev-parse", ":toolchains/grub"), first)
        self.git(self.checkout, "update-index", "--cacheinfo",
                 f"160000,{third},toolchains/grub")
        (grub / "source").write_text("local while parent updates\n")
        result = self.run_launcher(None, "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), parent_next)
        self.assertEqual((grub / "source").read_text(), "local while parent updates\n")
        self.git(grub, "restore", "source")
        # An unchanged parent still reconciles stale initialized checkouts.
        self.git(grub, "checkout", "-q", "--detach", first)
        result = self.run_launcher(None, "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(grub, "rev-parse", "HEAD"), second)
        # Offline updates never move either checkout.
        self.git(grub, "checkout", "-q", "--detach", first)
        result = self.run_launcher(None, "update", SEABIOS_AUTO_PULL="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(grub, "rev-parse", "HEAD"), first)
        # Staged gitlinks remain distinct from committed gitlinks.
        self.git(self.checkout, "update-index", "--cacheinfo",
                 f"160000,{first},toolchains/grub")
        result = self.run_launcher(None, "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(grub, "rev-parse", "HEAD"), first)
        self.git(self.checkout, "update-index", "--cacheinfo",
                 f"160000,{second},toolchains/grub")
        # A developer checkout is never silently reset.
        (grub / "source").write_text("local\n")
        result = self.run_launcher(None, "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((grub / "source").read_text(), "local\n")
        self.assertEqual(self.git(grub, "rev-parse", "HEAD"), first)
        self.assertFalse(self.log.exists())

    def test_selected_git_used_for_parent_fetch(self):
        import shlex
        provider = self.work / "selected git"
        trace = self.work / "seed-trace"
        provider.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> " +
                            shlex.quote(str(trace)) + "\nexec " +
                            shlex.quote(shutil.which("git")) + ' "$@"\n')
        provider.chmod(0o755)
        head = self.advance()
        result = self.run_launcher(None, "update", SEABIOS_GIT_SEED=str(provider))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), head)
        self.assertIn("fetch --no-tags --no-recurse-submodules -- origin refs/heads/main",
                      trace.read_text())
        self.assertIn("merge --ff-only", trace.read_text())

    def test_update_only_does_not_require_make(self):
        head = self.advance()
        r = self.run_launcher(None, "update", MAKE="/missing")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.git(self.checkout, "rev-parse", "HEAD"), head)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
