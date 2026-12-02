"""Output: md sections, json shape, budget stop after N calls."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from radarhound import output as output_mod
from radarhound.chunking import Chunk
from radarhound.router import Decision
from radarhound.scope import ChangedFile, Scope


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


def _scope():
    return Scope(
        base_sha="b" * 40,
        head_sha="h" * 40,
        range_from="b" * 40,
        files=[
            ChangedFile(path="a.py", added=10, deleted=2, status="M"),
            ChangedFile(path="b.py", added=1, deleted=0, status="A"),
        ],
    )


def _decision():
    return Decision(review=True, depth="deep", reason="review: x; depth deep")


def _finding(severity="Critical", title="Null value written"):
    return {
        "severity": severity,
        "category": "state bookkeeping",
        "file": "a.py",
        "line_start": 3,
        "line_end": 4,
        "title": title,
        "body": "It writes None.",
        "trigger": "Save None.",
        "evidence": ["a.py:3"],
        "verdict": "CONFIRMED",
        "fp": "abc123",
    }


class OutputTest(unittest.TestCase):
    def _payload(self, **extra):
        scope = _scope()
        chunks = [Chunk(files=["a.py"], diff_lines=12),
                  Chunk(files=["b.py"], diff_lines=1)]
        payload = output_mod.build_payload(
            "r1", scope, _decision(), chunks, [_finding()],
            [{"finding": _finding("Minor", "Weak test"),
              "reason": "handled elsewhere"}],
            [_finding("Major", "Old declined")],
            [_finding("Major", "Old declined")],
            [{"engine": "fake", "seconds": 1.5}],
            None, {"hunt": "muse", "verify": "opencode"}, 2.5,
        )
        payload.update(extra)
        return payload, chunks, scope

    def test_json_shape(self):
        payload, _chunks, _scope = self._payload()
        for key in ("scope", "decision", "chunks", "findings", "refuted",
                    "suppressed", "still_open", "calls", "budget_hit"):
            self.assertIn(key, payload, key)
        self.assertIsNone(payload["budget_hit"])
        self.assertEqual(payload["calls"]["count"], 1)
        self.assertEqual(payload["calls"]["seconds"], 1.5)

    def test_md_has_all_sections(self):
        payload, chunks, scope = self._payload()
        text = output_mod.render_markdown(payload, chunks, scope)
        for section in ("Range:", "Files:", "Depth:", "Engines:",
                        "Minutes:", "Calls:", "## Walk-through",
                        "| a.py | 10 | 2 | 1 |", "## Critical",
                        "### Critical: Null value written", "a.py:3-4",
                        "Trigger:", "Evidence:", "Verdict: CONFIRMED",
                        "## Still open", "## Suppressed (declined before)",
                        "## Refuted by the verifier"):
            self.assertIn(section, text, section)

    def test_md_budget_note(self):
        payload, chunks, scope = self._payload(budget_hit="max_calls hit")
        text = output_mod.render_markdown(payload, chunks, scope)
        self.assertIn("Budget hit: max_calls hit", text)

    def test_write_review_writes_both(self):
        payload, chunks, scope = self._payload()
        tmp = Path(tempfile.mkdtemp(prefix="rh-test-output-")).resolve()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        json_path, md_path = output_mod.write_review(tmp, "r1", payload,
                                                     chunks, scope)
        self.assertTrue(Path(json_path).is_file())
        self.assertTrue(Path(md_path).is_file())
        back = json.loads(Path(json_path).read_text(encoding="utf-8"))
        self.assertEqual(back["id"], "r1")


class BudgetStopTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="rh-test-budget-")).resolve()
        _git(self.repo, "init", "-b", "main")
        _git(self.repo, "config", "user.name", "RH Test")
        _git(self.repo, "config", "user.email", "rh-test@example.com")
        (self.repo / "base.txt").write_text("base\n", encoding="utf-8")
        _git(self.repo, "add", "base.txt")
        _git(self.repo, "commit", "-m", "base")
        _git(self.repo, "checkout", "-b", "feat")
        (self.repo / "one.py").write_text("print(1)\n", encoding="utf-8")
        (self.repo / "two.py").write_text("print(2)\n", encoding="utf-8")
        _git(self.repo, "add", "one.py", "two.py")
        _git(self.repo, "commit", "-m", "two files")
        self.old_cwd = Path.cwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.old_cwd)
        self.addCleanup(shutil.rmtree, str(self.repo), True)
        from radarhound.cli import main

        self.assertEqual(main(["init"]), 0)
        conf = self.repo / ".radarhound" / "config.toml"
        conf.write_text(
            "hunt_engines = [\"fake\"]\n"
            "verify_engine = \"fake\"\n"
            "max_calls_per_review = 1\n"
            "calls_per_file = 0\n"
            "chunk_diff_lines = 1\n",
            encoding="utf-8",
        )
        from radarhound import canary as _canary_mod
        from radarhound.engines.fake import FakeEngine as _Fake
        entry = {"engine": "fake", "find": True, "write_blocked": True,
                 "shell_blocked": True, "effort_names": [], "seconds": 0.1,
                 "help_excerpt": "", "ts": "2026-01-01T00:00:00+00:00",
                 "cmd_hash": _canary_mod.engine_cmd_hash(_Fake())}
        (self.repo / ".radarhound" / "canary.json").write_text(
            json.dumps({"fake": entry}), encoding="utf-8")

    def test_budget_stop_after_n_calls(self):
        import json as json_mod

        from radarhound.engines.fake import FakeEngine
        from radarhound.review import run_review

        hunt_answer = json_mod.dumps({
            "severity": "Minor", "category": "tests tell the truth",
            "file": "one.py", "line_start": 1, "line_end": 1,
            "title": "No test for print", "body": "Untested.",
            "trigger": "Run it.", "evidence": ["one.py:1"],
        }) + "\n" + '{"done": true, "files_read": 1}\n'
        verify_answer = json_mod.dumps({
            "index": 0, "verdict": "CONFIRMED",
            "why": "yes", "evidence": ["one.py:1"],
        })
        engines = {"fake": FakeEngine(
            responses={"*": hunt_answer},
        )}

        def verify_only(task, workdir, tools, model, effort):
            if task.startswith("## Findings under review"):
                return verify_answer
            return hunt_answer

        engines["fake"].responses = verify_only
        err = io.StringIO()
        with redirect_stderr(err):
            info = run_review(engines=engines)
        self.assertIn("max_calls_per_review", info["budget_hit"])
        self.assertEqual(len(info["calls"]), 1)
        payload = json.loads(Path(info["json"]).read_text(encoding="utf-8"))
        self.assertIn("max_calls_per_review", payload["budget_hit"])
        md = Path(info["md"]).read_text(encoding="utf-8")
        self.assertIn("Budget hit", md)


if __name__ == "__main__":
    unittest.main()
