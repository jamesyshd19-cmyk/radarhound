"""Snapshot (uncommitted form): modified, staged and untracked files appear."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from radarhound.snapshot import Snapshot


def _git(repo, *args):
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), proc.stderr))
    return proc.stdout


def _make_repo():
    repo = Path(tempfile.mkdtemp(prefix="rh-test-snapun-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", ".gitignore", "base.txt")
    _git(repo, "commit", "-m", "base")
    return repo


class SnapshotUncommittedTest(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(self.repo), True)

    def test_uncommitted_changes_appear_and_index_untouched(self):
        (self.repo / "base.txt").write_text("modified\n", encoding="utf-8")
        (self.repo / "staged.txt").write_text("staged\n", encoding="utf-8")
        _git(self.repo, "add", "staged.txt")
        (self.repo / "fresh.txt").write_text("fresh\n", encoding="utf-8")
        (self.repo / "ignored.txt").write_text("ignored\n", encoding="utf-8")

        before_status = _git(self.repo, "status", "--porcelain")
        before_cached = _git(self.repo, "diff", "--cached")
        self.assertIn("fresh.txt", before_status)

        with Snapshot(self.repo, uncommitted=True) as path:
            snap = Path(path)
            self.assertEqual(
                (snap / "base.txt").read_text(encoding="utf-8"), "modified\n"
            )
            self.assertEqual(
                (snap / "staged.txt").read_text(encoding="utf-8"), "staged\n"
            )
            self.assertEqual(
                (snap / "fresh.txt").read_text(encoding="utf-8"), "fresh\n"
            )
            self.assertFalse((snap / "ignored.txt").exists())
        self.assertFalse(Path(path).exists())

        after_status = _git(self.repo, "status", "--porcelain")
        after_cached = _git(self.repo, "diff", "--cached")
        self.assertEqual(after_status, before_status)
        self.assertEqual(after_cached, before_cached)


if __name__ == "__main__":
    unittest.main()
