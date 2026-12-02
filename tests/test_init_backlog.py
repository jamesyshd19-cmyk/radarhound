"""B35b: ``rh init`` proposes a backlog file."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from radarhound import config as config_mod
from radarhound.cli import main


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
    repo = Path(tempfile.mkdtemp(prefix="rh-test-b35b-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    return repo


def _run_init():
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(["init"])
    return code, out.getvalue()


def _project_json(repo):
    return json.loads(
        (repo / ".radarhound" / "project.json").read_text(encoding="utf-8"))


class BacklogInitTest(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo()
        self.old_cwd = Path.cwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.old_cwd)
        self.addCleanup(shutil.rmtree, str(self.repo), True)

    def test_two_backlog_files_proposed(self):
        (self.repo / "docs").mkdir(parents=True, exist_ok=True)
        (self.repo / "audit" / "x").mkdir(parents=True, exist_ok=True)
        (self.repo / "docs" / "BACKLOG.md").write_text(
            "# backlog\n", encoding="utf-8")
        (self.repo / "audit" / "x" / "backlog.md").write_text(
            "# backlog\n", encoding="utf-8")
        (self.repo / "docs" / "notes.md").write_text(
            "# notes\n", encoding="utf-8")
        code, _out = _run_init()
        self.assertEqual(code, 0)
        cfg = config_mod.load(self.repo)
        self.assertEqual(
            cfg.backlog_files, ["audit/x/backlog.md", "docs/BACKLOG.md"])
        self.assertEqual(
            _project_json(self.repo)["backlog_sources"],
            ["audit/x/backlog.md", "docs/BACKLOG.md"])

    def test_no_backlog_files_gives_empty_list(self):
        code, _out = _run_init()
        self.assertEqual(code, 0)
        cfg = config_mod.load(self.repo)
        self.assertEqual(cfg.backlog_files, [])

    def test_seven_files_capped_at_five_with_truncated_note(self):
        for number in range(1, 8):
            (self.repo / ("backlog-%d.md" % number)).write_text(
                "# backlog\n", encoding="utf-8")
        code, _out = _run_init()
        self.assertEqual(code, 0)
        result = _project_json(self.repo)
        self.assertEqual(
            result["backlog_sources"],
            ["backlog-1.md", "backlog-2.md", "backlog-3.md",
             "backlog-4.md", "backlog-5.md"])
        self.assertEqual(result["truncated"].get("backlog_sources"), 7)
        cfg = config_mod.load(self.repo)
        self.assertEqual(
            cfg.backlog_files,
            ["backlog-1.md", "backlog-2.md", "backlog-3.md",
             "backlog-4.md", "backlog-5.md"])


if __name__ == "__main__":
    unittest.main()
