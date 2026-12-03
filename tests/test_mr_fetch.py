"""`rh review --mr N` fetches a head it does not have yet (#39)."""

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tests.test_fetch_scope_timing import (
    FakeGlab, _empty_engines, _git, _make_repo, _write_config_canary)


class MrFetchTest(unittest.TestCase):
    def setUp(self):
        # "gitlab" plays the GitLab project group/sub: a bare repository
        # whose path ends in group/sub.git and that holds the MR ref.
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-mrfetch-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        work = _make_repo()
        self.addCleanup(shutil.rmtree, str(work), True)
        (work / "app.py").write_text("print(1)\n", encoding="utf-8")
        _git(work, "add", "app.py")
        _git(work, "commit", "-m", "base")
        self.base = _git(work, "rev-parse", "HEAD").strip()
        self.bare = self.tmp / "group" / "sub.git"
        self.bare.parent.mkdir(parents=True)
        _git(self.tmp, "clone", "--bare", "--quiet", str(work), str(self.bare))
        # The shadow clone: origin is another local checkout, and the
        # GitLab project is a second remote, as in a real shadow clone.
        self.repo = self.tmp / "shadow"
        _git(self.tmp, "clone", "--quiet", str(work), str(self.repo))
        _git(self.repo, "config", "user.name", "RH Test")
        _git(self.repo, "config", "user.email", "rh-test@example.com")
        _git(self.repo, "remote", "add", "gitlab", str(self.bare))
        # A push to the MR after the shadow last fetched.
        _git(work, "checkout", "-b", "feat-mr")
        (work / "app.py").write_text("print(2)\n", encoding="utf-8")
        _git(work, "add", "app.py")
        _git(work, "commit", "-m", "feat change")
        self.head = _git(work, "rev-parse", "HEAD").strip()
        _git(work, "push", "--quiet", str(self.bare),
             "HEAD:refs/merge-requests/10/head")
        self.old_cwd = Path.cwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.old_cwd)
        from radarhound.cli import main as _main
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(_main(["init"]), 0)
        _write_config_canary(self.repo, 'gitlab_project = "group/sub"\n')

    def _mr(self):
        return {"source_branch": "feat-mr",
                "diff_refs": {"base_sha": self.base, "start_sha": self.base,
                              "head_sha": self.head}}

    def test_missing_head_is_fetched_from_the_gitlab_remote(self):
        from radarhound.review import run_review

        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            info = run_review(repo=self.repo, mr=10,
                              client=FakeGlab(self._mr()),
                              engines=_empty_engines(), scope_choice="mr")
        payload = json.loads(Path(info["json"]).read_text(encoding="utf-8"))
        self.assertTrue(payload["range"].endswith(self.head))

    def test_no_fetch_exits_2_and_names_the_fetch(self):
        from radarhound.review import run_review

        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err), \
                self.assertRaises(SystemExit) as raised:
            run_review(repo=self.repo, mr=10, client=FakeGlab(self._mr()),
                       engines=_empty_engines(), scope_choice="mr",
                       no_fetch=True)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("git fetch gitlab refs/merge-requests/10/head",
                      err.getvalue())


class StaleBaseTest(unittest.TestCase):
    """The base is behind the same branch on another remote (#40)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-stale-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        hosted = _make_repo()
        self.addCleanup(shutil.rmtree, str(hosted), True)
        # "local" is a stale checkout of the hosted repository.
        self.local = self.tmp / "local"
        _git(self.tmp, "clone", "--quiet", str(hosted), str(self.local))
        (hosted / "merged.py").write_text("merged = 1\n", encoding="utf-8")
        _git(hosted, "add", "merged.py")
        _git(hosted, "commit", "-m", "already merged upstream")
        # The review clone: origin is the stale checkout, "hosted" the host.
        self.repo = self.tmp / "shadow"
        _git(self.tmp, "clone", "--quiet", str(self.local), str(self.repo))
        _git(self.repo, "config", "user.name", "RH Test")
        _git(self.repo, "config", "user.email", "rh-test@example.com")
        _git(self.repo, "remote", "add", "hosted", str(hosted))
        _git(self.repo, "fetch", "--quiet", "hosted")
        _git(self.repo, "checkout", "--quiet", "-b", "feat", "hosted/main")
        (self.repo / "f.py").write_text("feat = 1\n", encoding="utf-8")
        _git(self.repo, "add", "f.py")
        _git(self.repo, "commit", "-m", "feat")

    def test_a_stale_base_is_refused_and_the_fresh_one_named(self):
        from radarhound.review import run_review

        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err), \
                self.assertRaises(SystemExit) as raised:
            run_review(repo=self.repo, base="origin/main", head="feat",
                       dry_run=True)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("origin/main is 1 commits behind hosted/main",
                      err.getvalue())
        self.assertIn("pass --base hosted/main", err.getvalue())

    def test_the_fresh_base_reviews_only_the_branch(self):
        from radarhound.review import run_review

        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            info = run_review(repo=self.repo, base="hosted/main",
                              head="feat", dry_run=True)
        self.assertEqual([item.path for item in info["scope"].files],
                         ["f.py"])


if __name__ == "__main__":
    unittest.main()
