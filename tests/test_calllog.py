"""Fake engine + call log: canned answers and one JSON line per call."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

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


REQUIRED_KEYS = (
    "ts",
    "engine",
    "model",
    "effort",
    "tools",
    "seconds",
    "rc",
    "task_chars",
    "answer_chars",
    "review_id",
    "pass",
)


class CallLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-calllog-")).resolve()
        _git(self.tmp, "init", "-b", "main")
        _git(self.tmp, "config", "user.name", "RH Test")
        _git(self.tmp, "config", "user.email", "rh-test@example.com")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_dict_responses_record_one_json_line(self):
        calls = self.tmp / "calls.jsonl"
        engine = FakeEngine(
            responses={"hello": "world"},
            calls_file=calls,
            review_id="r1",
            pass_name="hunt",
        )
        result = engine.run("hello", self.tmp, "readonly", model="m", effort="low")
        self.assertEqual(result.text, "world")
        self.assertEqual(result.rc, 0)
        self.assertEqual(len(engine.calls), 1)
        lines = calls.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        for key in REQUIRED_KEYS:
            self.assertIn(key, entry)
        self.assertEqual(entry["engine"], "fake")
        self.assertEqual(entry["model"], "m")
        self.assertEqual(entry["effort"], "low")
        self.assertEqual(entry["tools"], "readonly")
        self.assertEqual(entry["task_chars"], len("hello"))
        self.assertEqual(entry["answer_chars"], len("world"))
        self.assertEqual(entry["review_id"], "r1")
        self.assertEqual(entry["pass"], "hunt")

    def test_callable_responses(self):
        calls = self.tmp / "calls2.jsonl"
        engine = FakeEngine(
            responses=lambda task, workdir, tools, model, effort: "made:" + task,
            calls_file=calls,
            review_id="r2",
            pass_name="verify",
        )
        result = engine.run("abc", self.tmp, "none", model="m", effort="low")
        self.assertEqual(result.text, "made:abc")
        lines = calls.read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 1)
        entry = json.loads(lines[0])
        for key in REQUIRED_KEYS:
            self.assertIn(key, entry)
        self.assertEqual(entry["answer_chars"], len("made:abc"))


if __name__ == "__main__":
    unittest.main()
