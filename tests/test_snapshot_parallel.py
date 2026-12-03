"""Snapshots opened at the same time never share a git worktree name."""

import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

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

    def test_worktree_commands_never_overlap(self):
        # git reads every other worktree's files while it adds one, and
        # fails on a file that another add or remove is writing. Unique
        # names do not prevent that; running one at a time does.
        from radarhound import gitutil

        real_run = gitutil.run
        guard = threading.Lock()
        state = {"active": 0, "most": 0, "seen": 0}

        def counting_run(args, *rest, **kwargs):
            if not args or args[0] != "worktree":
                return real_run(args, *rest, **kwargs)
            with guard:
                state["active"] += 1
                state["seen"] += 1
                state["most"] = max(state["most"], state["active"])
            try:
                time.sleep(0.02)
                return real_run(args, *rest, **kwargs)
            finally:
                with guard:
                    state["active"] -= 1

        errors = []
        start = threading.Barrier(4)

        def work():
            try:
                start.wait(timeout=30)
                for _ in range(2):
                    with Snapshot(self.repo, head="HEAD"):
                        pass
            except Exception as exc:
                errors.append(repr(exc))

        with mock.patch.object(gitutil, "run", counting_run):
            threads = [threading.Thread(target=work) for _ in range(4)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=120)
        self.assertEqual(errors, [])
        self.assertEqual(state["seen"], 4 * 2 * 3)  # add, remove, prune
        self.assertEqual(state["most"], 1)

    def test_a_half_written_worktree_file_is_tried_again(self):
        # The same collision with another process cannot be locked out
        # here, so that error is retried.
        from radarhound import gitutil

        real_run = gitutil.run
        calls = {"add": 0}

        def flaky_run(args, *rest, **kwargs):
            if list(args[:2]) == ["worktree", "add"]:
                calls["add"] += 1
                if calls["add"] == 1:
                    # A failed add can leave its folder behind; the retry
                    # only works if that folder is removed first.
                    leftover = Path(args[3])
                    leftover.mkdir(parents=True)
                    (leftover / "half.txt").write_text("x", encoding="utf-8")
                    raise gitutil.GitError(
                        "git worktree add failed (exit 128)",
                        stderr="fatal: failed to read .git/worktrees/"
                               "wt-other/commondir: Undefined error: 0")
            return real_run(args, *rest, **kwargs)

        with mock.patch.object(gitutil, "run", flaky_run), \
                mock.patch("time.sleep"):
            with Snapshot(self.repo, head="HEAD") as path:
                self.assertTrue((path / "file.txt").is_file())
        self.assertEqual(calls["add"], 2)

    def test_another_git_error_is_not_retried(self):
        from radarhound import gitutil

        real_run = gitutil.run
        calls = {"add": 0}

        def failing_add(args, *rest, **kwargs):
            if list(args[:2]) == ["worktree", "add"]:
                calls["add"] += 1
                raise gitutil.GitError(
                    "git worktree add failed (exit 128)",
                    stderr="fatal: invalid reference: deadbeef")
            return real_run(args, *rest, **kwargs)

        with mock.patch.object(gitutil, "run", failing_add),                 mock.patch("time.sleep") as slept:
            with self.assertRaises(gitutil.GitError):
                with Snapshot(self.repo, head="HEAD"):
                    pass
        self.assertEqual(calls["add"], 1)
        slept.assert_not_called()


if __name__ == "__main__":
    unittest.main()
