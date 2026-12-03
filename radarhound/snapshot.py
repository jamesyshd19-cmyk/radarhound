"""Snapshots: read-only worktrees of a commit (B1a).

Head form ``with Snapshot(repo, head="<ref>") as path:`` runs
``git worktree add --detach <tmp> <sha>`` under the system temp dir and
removes the worktree on exit. Uncommitted form
``Snapshot(repo, uncommitted=True)`` builds a snapshot commit out of HEAD
plus the working tree, index and untracked (non-ignored) files without
touching the user's real index or working tree.
"""

from __future__ import annotations

import shutil
import tempfile
import threading
from pathlib import Path

# ``git worktree add`` reads the bookkeeping files of every other worktree
# of the repository, and can find one that another ``add`` or ``remove``
# is writing at that moment ("failed to read .git/worktrees/<name>/
# commondir"). So only one worktree command runs at a time per repository
# in this process, and the same error from another process is retried.
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _worktree_lock(repo):
    """The lock that serialises worktree commands for ``repo``."""
    import os

    key = os.path.normcase(os.path.realpath(str(repo)))
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = _LOCKS[key] = threading.Lock()
        return lock


def _is_transient(exc):
    """A worktree error that goes away when the command is run again."""
    text = ("%s %s" % (exc, getattr(exc, "stderr", ""))).lower()
    return "lock" in text or "commondir" in text


class Snapshot:
    """Context manager yielding the path of a throw-away worktree."""

    def __init__(self, repo=None, head=None, uncommitted=False):
        self.repo = Path(repo) if repo is not None else Path.cwd()
        self.head = head
        self.uncommitted = bool(uncommitted)
        self._tmpdir = None
        self._worktree = None
        self._indexdir = None
        self.path = None

    def __enter__(self):
        import os
        import time

        from . import gitutil

        self._tmpdir = Path(
            os.path.realpath(tempfile.mkdtemp(prefix="rh-snap-")))
        try:
            # git registers a worktree under its folder name
            # (.git/worktrees/<name>). One shared name makes snapshots
            # opened at the same time race for it, so each gets its own.
            self._worktree = self._tmpdir / (
                "wt-" + self._tmpdir.name[len("rh-snap-"):])
            if self.uncommitted:
                commit = self._commit_uncommitted()
            else:
                ref = self.head if self.head is not None else "HEAD"
                commit = gitutil.run(["rev-parse", ref], cwd=self.repo).strip()
            attempts = 0
            while True:
                try:
                    with _worktree_lock(self.repo):
                        gitutil.run(
                            ["worktree", "add", "--detach",
                             str(self._worktree), commit],
                            cwd=self.repo,
                        )
                    break
                except gitutil.GitError as exc:
                    if _is_transient(exc) and attempts < 3:
                        attempts += 1
                        # A failed add can leave its folder behind; the
                        # next try needs the path free again.
                        shutil.rmtree(str(self._worktree),
                                      ignore_errors=True)
                        time.sleep(1)
                        continue
                    raise
        except Exception:
            # ``__exit__`` never runs when ``__enter__`` raises, so clean
            # up the temp dirs created above before re-raising (no
            # ``rh-snap-*`` / ``rh-idx-*`` dir is left behind).
            if self._tmpdir is not None:
                shutil.rmtree(str(self._tmpdir), ignore_errors=True)
            if self._indexdir is not None:
                shutil.rmtree(str(self._indexdir), ignore_errors=True)
            self._tmpdir = None
            self._indexdir = None
            self._worktree = None
            raise
        self.path = self._worktree
        return self._worktree

    def __exit__(self, exc_type, exc, tb):
        from . import gitutil

        try:
            if self._worktree is not None:
                with _worktree_lock(self.repo):
                    try:
                        gitutil.run(
                            ["worktree", "remove", "--force",
                             str(self._worktree)],
                            cwd=self.repo,
                        )
                    except Exception:
                        pass
                    try:
                        gitutil.run(["worktree", "prune"], cwd=self.repo)
                    except Exception:
                        pass
        finally:
            if self._tmpdir is not None:
                shutil.rmtree(str(self._tmpdir), ignore_errors=True)
            if self._indexdir is not None:
                shutil.rmtree(str(self._indexdir), ignore_errors=True)
        return False

    def _commit_uncommitted(self):
        """Build a commit of HEAD + working tree + index + untracked files."""
        import os

        from . import gitutil

        # A directory that is fresh (so the index path inside it cannot
        # exist yet); never a pre-created empty file.
        self._indexdir = Path(
            os.path.realpath(tempfile.mkdtemp(prefix="rh-idx-")))
        index_file = self._indexdir / "index"
        env = {"GIT_INDEX_FILE": str(index_file)}
        gitutil.run(["read-tree", "HEAD"], cwd=self.repo, env=env)
        gitutil.run(["add", "-A"], cwd=self.repo, env=env)
        tree = gitutil.run(["write-tree"], cwd=self.repo, env=env).strip()
        parent = gitutil.run(["rev-parse", "HEAD"], cwd=self.repo).strip()
        commit = gitutil.run(
            [
                "-c",
                "user.name=rh",
                "-c",
                "user.email=rh@localhost",
                "commit-tree",
                tree,
                "-p",
                parent,
                "-m",
                "rh snapshot",
            ],
            cwd=self.repo,
        ).strip()
        return commit
