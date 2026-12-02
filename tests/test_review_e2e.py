"""End-to-end with fake engines: review produces findings in json and md."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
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


def _make_repo_with_change():
    repo = Path(tempfile.mkdtemp(prefix="rh-test-e2e-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    _git(repo, "checkout", "-b", "feat")
    (repo / "code.py").write_text("print('hi')\n", encoding="utf-8")
    _git(repo, "add", "code.py")
    _git(repo, "commit", "-m", "add code")
    return repo


HUNT_ANSWER = "\n".join([
    json.dumps({
        "severity": "Critical", "category": "state bookkeeping",
        "file": "code.py", "line_start": 1, "line_end": 1,
        "title": "Unflushed write on error path",
        "body": "The error path skips the flush.",
        "trigger": "Raise inside the block.",
        "evidence": ["code.py:1"],
    }),
    json.dumps({
        "severity": "Minor", "category": "tests tell the truth",
        "file": "code.py", "line_start": 1, "line_end": 1,
        "title": "No test for the error path",
        "body": "Nothing covers it.",
        "trigger": "Break the block.",
        "evidence": ["code.py:1"],
    }),
    '{"done": true, "files_read": 1}',
])

VERIFY_ANSWER = "\n".join([
    json.dumps({"index": 0, "verdict": "CONFIRMED",
                "why": "real", "evidence": ["code.py:1"]}),
    json.dumps({"index": 1, "verdict": "REFUTED",
                "why": "covered elsewhere", "evidence": ["code.py:1"]}),
])


def _respond(task, workdir, tools, model, effort):
    if task.startswith("## Findings under review"):
        return VERIFY_ANSWER
    return HUNT_ANSWER


def _setup(repo, extra_config=""):
    from radarhound.cli import main

    old_cwd = Path.cwd()
    os.chdir(repo)
    main(["init"])
    os.chdir(old_cwd)
    (repo / ".radarhound" / "config.toml").write_text(
        'hunt_engines = ["fake"]\nverify_engine = "fake"\n'
        'hunt_mode = "sweep"\n' + extra_config,
        encoding="utf-8",
    )
    from radarhound import canary as _canary_mod
    from radarhound.engines.fake import FakeEngine as _Fake
    entry = {"engine": "fake", "find": True, "write_blocked": True,
             "shell_blocked": True, "effort_names": [], "seconds": 0.1,
             "help_excerpt": "", "ts": "2026-01-01T00:00:00+00:00",
             "cmd_hash": _canary_mod.engine_cmd_hash(_Fake())}
    (repo / ".radarhound" / "canary.json").write_text(
        json.dumps({"fake": entry}), encoding="utf-8")


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo_with_change()
        self.addCleanup(shutil.rmtree, str(self.repo), True)
        _setup(self.repo)

    def test_review_produces_findings_in_json_and_md(self):
        from radarhound.review import run_review

        info = run_review(repo=self.repo,
                          engines={"fake": FakeEngine(responses=_respond)})
        self.assertEqual(len(info["findings"]), 1)
        self.assertEqual(info["findings"][0]["title"],
                         "Unflushed write on error path")
        self.assertEqual(info["findings"][0]["verdict"], "CONFIRMED")
        self.assertEqual(len(info["refuted"]), 1)
        self.assertEqual(info["refuted"][0]["reason"], "covered elsewhere")
        self.assertIsNone(info["budget_hit"])

        payload = json.loads(
            Path(info["json"]).read_text(encoding="utf-8"))
        self.assertEqual(len(payload["findings"]), 1)
        self.assertEqual(len(payload["refuted"]), 1)
        self.assertEqual(payload["calls"]["count"], 2)
        self.assertIn("engines", payload)

        md = Path(info["md"]).read_text(encoding="utf-8")
        self.assertIn("### Critical: Unflushed write on error path", md)
        self.assertIn("## Refuted by the verifier", md)
        self.assertIn("## Suppressed (declined before)", md)
        self.assertIn("## Still open", md)

        store = [
            json.loads(line)
            for line in (self.repo / ".radarhound"
                         / "findings.jsonl").read_text(
                             encoding="utf-8").splitlines()
        ]
        self.assertEqual(len(store), 1)
        self.assertEqual(store[0]["status"], "open")

        calls = [
            json.loads(line)
            for line in (self.repo / ".radarhound"
                         / "calls.jsonl").read_text(
                             encoding="utf-8").splitlines()
        ]
        self.assertEqual([entry["pass"] for entry in calls],
                         ["hunt", "verify"])

    def test_effort_outside_list_warns(self):
        from radarhound.review import run_review

        (self.repo / ".radarhound" / "config.toml").write_text(
            'hunt_engines = ["fake"]\nverify_engine = "fake"\n'
            '[engines.fake]\neffort = "ultra"\n',
            encoding="utf-8",
        )
        from radarhound import canary as _canary_mod
        from radarhound.engines.fake import FakeEngine as _Fake
        entry = {"engine": "fake", "find": True, "write_blocked": True,
                 "shell_blocked": True,
                 "effort_names": ["low", "medium", "high"], "seconds": 0.1,
                 "help_excerpt": "", "ts": "2026-01-01T00:00:00+00:00",
                 "cmd_hash": _canary_mod.engine_cmd_hash(_Fake())}
        (self.repo / ".radarhound" / "canary.json").write_text(
            json.dumps({"fake": entry}), encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            run_review(repo=self.repo,
                       engines={"fake": FakeEngine(responses=_respond)})
        self.assertIn("fake", err.getvalue())
        self.assertIn("ultra", err.getvalue())


if __name__ == "__main__":
    unittest.main()
