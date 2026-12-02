"""Snapshot (head form): head tree only, worktree removed even on error."""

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
    repo = Path(tempfile.mkdtemp(prefix="rh-test-snaphead-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "file.txt").write_text("v1\n", encoding="utf-8")
    _git(repo, "add", "file.txt")
    _git(repo, "commit", "-m", "v1")
    return repo


def _worktree_count(repo):
    out = _git(repo, "worktree", "list", "--porcelain")
    return sum(1 for line in out.splitlines() if line.startswith("worktree "))


class SnapshotHeadTest(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(self.repo), True)

    def test_snapshot_holds_head_tree_only(self):
        (self.repo / "file.txt").write_text("v2-uncommitted\n", encoding="utf-8")
        with Snapshot(self.repo, head="HEAD") as path:
            snap = Path(path)
            self.assertTrue(snap.is_dir())
            self.assertEqual((snap / "file.txt").read_text(encoding="utf-8"), "v1\n")
        # Worktree removed after the block; the working tree is untouched.
        self.assertFalse(Path(path).exists())
        self.assertEqual(_worktree_count(self.repo), 1)
        self.assertEqual(
            (self.repo / "file.txt").read_text(encoding="utf-8"), "v2-uncommitted\n"
        )

    def test_snapshot_removed_after_exception(self):
        with self.assertRaises(RuntimeError):
            with Snapshot(self.repo, head="HEAD") as path:
                held = Path(path)
                self.assertTrue((held / "file.txt").is_file())
                raise RuntimeError("boom")
        self.assertFalse(held.exists())
        self.assertEqual(_worktree_count(self.repo), 1)


if __name__ == "__main__":
    unittest.main()
