"""Snapshots opened at the same time never share a git worktree name."""

import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from radarhound.snapshot import Snapshot


def _git(repo, *args):
    proc = subprocess.run(
        ["git", *args], cwd=str(repo), capture_output=True, text=True,
        encoding="utf-8")
    if proc.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), proc.stderr))
    return proc.stdout


class SnapshotParallelTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="rh-test-snappar-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.repo), True)
        _git(self.repo, "init", "-b", "main")
        _git(self.repo, "config", "user.name", "RH Test")
        _git(self.repo, "config", "user.email", "rh-test@example.com")
        (self.repo / "file.txt").write_text("v1\n", encoding="utf-8")
        _git(self.repo, "add", "file.txt")
        _git(self.repo, "commit", "-m", "v1")

    def test_each_snapshot_registers_under_its_own_name(self):
        # git keeps a worktree's data in .git/worktrees/<folder name>. With
        # one shared folder name, a prune that started for a finished
        # snapshot could delete the data of a new one that reused the name.
        with Snapshot(self.repo, head="HEAD") as first:
            with Snapshot(self.repo, head="HEAD") as second:
                self.assertNotEqual(first.name, second.name)
                registered = sorted(
                    p.name for p in (self.repo / ".git" / "worktrees").iterdir())
                self.assertEqual(registered, sorted([first.name, second.name]))
        self.assertEqual(_git(self.repo, "worktree", "list").count("\n"), 1)

    def test_snapshots_from_several_threads_all_open(self):
        errors = []
        start = threading.Barrier(4)

        def work():
            try:
                start.wait(timeout=30)
                for _ in range(3):
                    with Snapshot(self.repo, head="HEAD") as path:
                        self.assertEqual(
                            (path / "file.txt").read_text(encoding="utf-8"),
                            "v1\n")
            except Exception as exc:  # collected for the main thread
                errors.append(repr(exc))

        threads = [threading.Thread(target=work) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=120)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
