"""Memory dir: learn/lessons/feedback/review honour --memory-dir (B3)."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from radarhound import feedback as feedback_mod
from radarhound import lessons as lessons_mod
from radarhound.cli import main
from radarhound.engines.fake import FakeEngine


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
    repo = Path(tempfile.mkdtemp(prefix="rh-test-memdir-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    return repo


class MemoryDirTest(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(self.repo), True)
        self.old_cwd = Path.cwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.old_cwd)
        self.assertEqual(main(["init"]), 0)
        self.mem = ".radarhound/memory-eval"

    def test_lessons_write_and_read_given_dir(self):
        record = lessons_mod.add_lesson(
            self.repo, "check", [], "Eval-only rule here.",
            memory_dir=self.mem)
        self.assertEqual(record["id"], "L1")
        self.assertTrue(
            (self.repo / self.mem / "lessons.jsonl").is_file())
        self.assertTrue(
            (self.repo / self.mem / "lessons.md").is_file())
        # Default memory is unchanged.
        self.assertEqual(lessons_mod.load_lessons(self.repo), [])
        loaded = lessons_mod.load_lessons(self.repo, self.mem)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["text"], "Eval-only rule here.")

    def test_feedback_writes_given_dir(self):
        feedback_mod.record_miss(
            self.repo, "a.py", "Miss title", "body", "Major",
            memory_dir=self.mem)
        self.assertTrue(
            (self.repo / self.mem / "feedback.jsonl").is_file())
        self.assertEqual(feedback_mod.load_feedback(self.repo), [])
        items = feedback_mod.load_feedback(self.repo, self.mem)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["kind"], "miss")

    def test_cli_lessons_add_list_with_memory_dir(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--memory-dir", self.mem, "lessons", "add",
                         "--kind", "check", "--text", "Eval rule."])
        self.assertEqual(code, 0)
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["--memory-dir", self.mem, "lessons", "list"])
        self.assertEqual(code, 0)
        self.assertIn("Eval rule.", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["lessons", "list"])
        self.assertEqual(code, 0)
        self.assertNotIn("Eval rule.", out.getvalue())

    def test_review_hits_go_to_memory_dir(self):
        _git(self.repo, "checkout", "-b", "feat")
        (self.repo / "one.py").write_text("print(1)\n", encoding="utf-8")
        _git(self.repo, "add", "one.py")
        _git(self.repo, "commit", "-m", "one file")
        (self.repo / ".radarhound" / "config.toml").write_text(
            'hunt_engines = ["fake"]\nverify_engine = "fake"\n',
            encoding="utf-8")
        from radarhound import canary as _canary_mod
        from radarhound.engines.fake import FakeEngine as _Fake
        (self.repo / ".radarhound" / "canary.json").write_text(
            json.dumps({"fake": {
                "engine": "fake", "find": True, "write_blocked": True,
                "shell_blocked": True, "effort_names": [],
                "seconds": 0.1, "help_excerpt": "",
                "ts": "2026-01-01T00:00:00+00:00",
                "cmd_hash": _canary_mod.engine_cmd_hash(_Fake())}}),
            encoding="utf-8")
        lessons_mod.add_lesson(
            self.repo, "check", [], "Print needs a test.",
            memory_dir=self.mem)
        hunt_answer = "\n".join([
            json.dumps({
                "severity": "Minor", "category": "tests tell the truth",
                "file": "one.py", "line_start": 1, "line_end": 1,
                "title": "No test", "body": "Untested.",
                "trigger": "Run it.", "evidence": ["one.py:1"],
                "lessons": ["L1"],
            }),
            '{"done": true, "files_read": 1}',
        ])
        verify_answer = json.dumps({
            "index": 0, "verdict": "CONFIRMED",
            "why": "yes", "evidence": ["one.py:1"]})

        def respond(task, workdir, tools, model, effort):
            if task.startswith("## Findings under review"):
                return verify_answer
            return hunt_answer

        from radarhound.review import run_review

        info = run_review(
            repo=self.repo,
            engines={"fake": FakeEngine(responses=respond)},
            memory_dir=self.mem)
        self.assertIn("findings", info)
        eval_lessons = lessons_mod.load_lessons(self.repo, self.mem)
        self.assertEqual(eval_lessons[0]["hits"], 1)
        self.assertEqual(lessons_mod.load_lessons(self.repo), [])


if __name__ == "__main__":
    unittest.main()
