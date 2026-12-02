"""B36: real token usage per engine call and in the review report.

T1-T9, using the harness rows from
" Harness": a fake claude-like CLI (python one-liner printing JSON plus
``output_json: True``) run through ``TemplateEngine`` (T1-T3, T7), the
shipped argv (T6), ``config.load`` (T8), ``build_payload`` /
``render_markdown`` (T5), and ``FakeEngine(usage=...)`` (T4, T5, T9).
"""

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from radarhound import budget as budget_mod
from radarhound import calllog as calllog_mod
from radarhound import config as config_mod
from radarhound import output as output_mod
from radarhound import review as review_mod
from radarhound.engines.fake import FakeEngine
from radarhound.engines.template import TemplateEngine, shipped_default
from radarhound.passes import verify as verify_mod
from radarhound.router import Decision
from radarhound.scope import Scope


def _workdir(prefix):
    path = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    return path


def _json_cli_spec(stdout_text):
    """Fake claude-like CLI: prints ``stdout_text`` (``_echo_spec`` shape)."""
    code = "import sys; sys.stdout.write(%r)" % (stdout_text,)
    return {
        "cmd_tools": [sys.executable, "-c", code, "{task_file}"],
        "cmd_notools": [sys.executable, "-c", code, "{task_file}"],
        "tools": "readonly",
        "output_json": True,
    }


def _run_json_stdout(stdout_text, tmp):
    engine = TemplateEngine(
        "t", _json_cli_spec(stdout_text), timeout_s=60,
        inline_max_chars=30000)
    return engine.run("task text", tmp, "readonly")


def _finding(title="some claim"):
    return {
        "severity": "Major",
        "category": "concurrency",
        "file": "a.py",
        "line_start": 3,
        "line_end": 4,
        "title": title,
        "body": "Something is wrong.",
        "trigger": "Run it twice.",
        "evidence": ["a.py:3"],
        "chunk": 1,
    }


def _confirming_answer(task, workdir, tools, model, effort):
    title = task.splitlines()[0] if task else "t"
    return json.dumps({
        "index": 0, "verdict": "CONFIRMED", "why": "ok", "evidence": [],
        "origin": "introduced", "stakes": "money", "visible": True,
        "likelihood": "common", "cost": "quick", "why_call": title,
    })


def _payload(tokens):
    scope = Scope(
        base_sha="b" * 40, head_sha="h" * 40, range_from="b" * 40,
        files=[], incremental=False)
    decision = Decision(review=True, depth="deep", reason="t")
    payload = output_mod.build_payload(
        "r5", scope, decision, [], [], [], [], [], [], None, {}, 0.0,
        tokens=tokens)
    return payload, scope


class JsonUsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36-t1-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_b36_t1_json_result_and_usage_mapped(self):
        stdout = json.dumps({
            "result": "hello answer",
            "usage": {
                "input_tokens": 10,
                "output_tokens": 20,
                "cache_read_input_tokens": 30,
                "cache_creation_input_tokens": 40,
            },
            "total_cost_usd": 0.12,
        })
        result = _run_json_stdout(stdout, self.tmp)
        self.assertEqual(result.text, "hello answer")
        self.assertEqual(result.usage, {
            "input": 10,
            "output": 20,
            "cache_read": 30,
            "cache_write": 40,
            "cost_usd": 0.12,
        })

    def test_b36_t2_fallbacks_keep_raw_text_and_no_usage(self):
        cases = [
            "just some words",
            "[1, 2]",
            json.dumps({"result": 123}),
        ]
        for stdout in cases:
            with self.subTest(stdout=stdout):
                result = _run_json_stdout(stdout, self.tmp)
                self.assertEqual(result.rc, 0)
                self.assertEqual(result.text, stdout.strip())
                self.assertIsNone(result.usage)

    def test_b36_t2_is_error_without_result_sets_rc_1(self):
        stdout = json.dumps({"is_error": True})
        result = _run_json_stdout(stdout, self.tmp)
        self.assertEqual(result.rc, 1)
        self.assertEqual(result.text, stdout.strip())
        self.assertIsNone(result.usage)

    def test_b36_t3_is_error_with_result_sets_rc_1(self):
        stdout = json.dumps({
            "result": "revived",
            "is_error": True,
            "usage": {"input_tokens": 1, "output_tokens": 2},
        })
        result = _run_json_stdout(stdout, self.tmp)
        self.assertEqual(result.rc, 1)
        self.assertEqual(result.text, "revived")
        self.assertEqual(result.usage, {"input": 1, "output": 2})

    def test_b36_t3_nonzero_rc_is_never_rewritten(self):
        stdout = json.dumps({"result": "revived", "is_error": True})
        code = "import sys; sys.stdout.write(%r); sys.exit(2)" % (stdout,)
        spec = _json_cli_spec(stdout)
        spec["cmd_tools"] = [sys.executable, "-c", code, "{task_file}"]
        spec["cmd_notools"] = [sys.executable, "-c", code, "{task_file}"]
        engine = TemplateEngine(
            "t", spec, timeout_s=60, inline_max_chars=30000)
        result = engine.run("task text", self.tmp, "readonly")
        self.assertEqual(result.rc, 2)
        self.assertEqual(result.text, "revived")


class TimeoutUsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36-t7-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_b36_t7_rc_124_keeps_raw_text_and_no_usage(self):
        code = ("import time; "
                "print('{\"result\": \"partial', flush=True); "
                "time.sleep(5)")
        spec = {
            "cmd_tools": [sys.executable, "-c", code, "{task_file}"],
            "cmd_notools": [sys.executable, "-c", code, "{task_file}"],
            "tools": "readonly",
            "output_json": True,
        }
        engine = TemplateEngine(
            "t", spec, timeout_s=1, inline_max_chars=30000)
        result = engine.run("task text", self.tmp, "readonly")
        self.assertEqual(result.rc, 124)
        self.assertEqual(result.text, '{"result": "partial')
        self.assertIsNone(result.usage)


class RecordUsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36-t4-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.calls = self.tmp / "calls.jsonl"

    def _base_kwargs(self):
        return {
            "engine": "e", "model": "m", "effort": "e",
            "tools": "readonly", "seconds": 1.0, "rc": 0,
            "task_chars": 3, "answer_chars": 5, "review_id": "r4",
            "pass_name": "verify",
        }

    def _last_entry(self):
        lines = self.calls.read_text(encoding="utf-8").splitlines()
        return json.loads(lines[-1])

    def test_b36_t4_usage_writes_the_five_fields(self):
        calllog_mod.record(
            self.calls,
            usage={"input": 1, "output": 2, "cache_read": 3,
                   "cache_write": 4, "cost_usd": 5.5},
            **self._base_kwargs())
        entry = self._last_entry()
        self.assertEqual(entry["in_tokens"], 1)
        self.assertEqual(entry["out_tokens"], 2)
        self.assertEqual(entry["cache_read_tokens"], 3)
        self.assertEqual(entry["cache_write_tokens"], 4)
        self.assertEqual(entry["cost_usd"], 5.5)

    def test_b36_t4_none_keeps_todays_keys(self):
        calllog_mod.record(self.calls, usage=None, **self._base_kwargs())
        entry = self._last_entry()
        self.assertEqual(set(entry), {
            "ts", "engine", "model", "effort", "tools", "seconds",
            "rc", "task_chars", "answer_chars", "review_id", "pass",
        })


class TokenTotalsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36-t5-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.calls = self.tmp / "calls.jsonl"

    def _record(self, review_id, usage):
        calllog_mod.record(
            self.calls, engine="e", model="m", effort="e",
            tools="readonly", seconds=1.0, rc=0, task_chars=3,
            answer_chars=5, review_id=review_id, pass_name="verify",
            usage=usage)

    def _write_three_calls(self):
        self._record("r5", {"input": 1000, "output": 200,
                            "cache_read": 300, "cache_write": 40,
                            "cost_usd": 1.5})
        self._record("r5", {"input": 500, "output": "bad",
                            "cache_read": 100, "cache_write": 10})
        self._record("r5", None)

    def test_b36_t5_totals_sum_by_rule_and_line_format(self):
        self._write_three_calls()
        totals = review_mod._token_totals(self.calls, "r5")
        self.assertEqual(totals["in"], 1500)
        self.assertEqual(totals["out"], 200)
        self.assertEqual(totals["cache_read"], 400)
        self.assertEqual(totals["cache_write"], 50)
        self.assertEqual(totals["cost_usd"], 1.5)
        self.assertEqual(totals["calls_with_usage"], 2)
        self.assertEqual(totals["calls"], 3)
        payload, scope = _payload(totals)
        text = output_mod.render_markdown(payload, [], scope)
        self.assertIn(
            "Tokens: in 1,500 (cache read 400, write 50) out 200, "
            "$1.50 (usage on 2 of 3 calls)", text)

    def test_b36_t5_exact_format_of_brief_example(self):
        tokens = {"in": 612340, "cache_read": 501200,
                  "cache_write": 40100, "out": 23950,
                  "cost_usd": 1.84, "calls_with_usage": 9, "calls": 9}
        payload, scope = _payload(tokens)
        text = output_mod.render_markdown(payload, [], scope)
        self.assertIn(
            "Tokens: in 612,340 (cache read 501,200, write 40,100) "
            "out 23,950, $1.84 (usage on 9 of 9 calls)", text)

    def test_b36_t5_no_usage_gives_none_and_no_line(self):
        self._record("r5", None)
        totals = review_mod._token_totals(self.calls, "r5")
        self.assertIsNone(totals)
        payload, scope = _payload(None)
        text = output_mod.render_markdown(payload, [], scope)
        self.assertNotIn("Tokens:", text)

    def test_b36_t5_old_payload_without_tokens_key_renders(self):
        self._write_three_calls()
        totals = review_mod._token_totals(self.calls, "r5")
        self.assertIsNotNone(totals)
        payload, scope = _payload(totals)
        del payload["tokens"]
        self.assertIsNone(payload.get("tokens"))
        text = output_mod.render_markdown(payload, [], scope)
        self.assertNotIn("Tokens:", text)


class ShippedArgvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36-t6-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_b36_t6_claude_gets_flag_muse_and_opencode_do_not(self):
        for name in ("claude", "claude-opus"):
            for tools in ("readonly", "none"):
                with self.subTest(engine=name, tools=tools):
                    engine = TemplateEngine(name, shipped_default(name))
                    argv, _stdin, _env = engine.build_command(
                        "t", self.tmp, tools)
                    self.assertEqual(argv[-2:], ["--output-format", "json"])
        for name in ("muse", "opencode"):
            for tools in ("readonly", "none"):
                with self.subTest(engine=name, tools=tools):
                    engine = TemplateEngine(name, shipped_default(name))
                    argv, _stdin, _env = engine.build_command(
                        "t", self.tmp, tools)
                    self.assertNotIn("--output-format", argv)

    def test_b36_t6_preset_flag_is_carried_once(self):
        argv_part = [sys.executable, "-c", "print(1)",
                     "--output-format", "json"]
        spec = {
            "cmd_tools": list(argv_part) + ["{task_file}"],
            "cmd_notools": list(argv_part) + ["{task_file}"],
            "tools": "readonly",
            "output_json": True,
        }
        engine = TemplateEngine(
            "t", spec, timeout_s=60, inline_max_chars=30000)
        argv, _stdin, _env = engine.build_command("t", self.tmp, "readonly")
        self.assertEqual(argv.count("--output-format"), 1)


class ConfigOutputJsonTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36-t8-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_b36_t8_project_false_disables_flag_without_warning(self):
        confdir = self.tmp / ".radarhound"
        confdir.mkdir(parents=True, exist_ok=True)
        (confdir / "config.toml").write_text(
            "[engines.claude]\noutput_json = false\n", encoding="utf-8")
        err = io.StringIO()
        with redirect_stderr(err):
            cfg = config_mod.load(self.tmp)
        self.assertNotIn("warning", err.getvalue())
        self.assertNotIn("output_json", err.getvalue())
        self.assertIs(cfg.engines["claude"].get("output_json"), False)
        engine = TemplateEngine("claude", cfg.engines["claude"])
        for tools in ("readonly", "none"):
            with self.subTest(tools=tools):
                argv, _stdin, _env = engine.build_command(
                    "t", self.tmp, tools)
                self.assertNotIn("--output-format", argv)


class VerifyUsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36-t9-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_b36_t9_verify_call_writes_usage_fields(self):
        calls = self.tmp / "calls.jsonl"
        usage = {"input": 100, "output": 50, "cache_read": 10,
                 "cache_write": 20, "cost_usd": 0.01}
        engine = FakeEngine(responses=_confirming_answer, usage=usage)
        cfg = config_mod.default_config()
        cfg.parallel = 1
        verify_mod.run_verify(
            [_finding("T9 finding")], "deep", engine, "t", cfg,
            self.tmp, budget_mod.Budget(40, 30), calls, "r9")
        rows = [json.loads(line) for line in
                calls.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        mine = [row for row in rows if row.get("review_id") == "r9"]
        self.assertTrue(mine)
        for row in mine:
            self.assertEqual(row["in_tokens"], 100)
            self.assertEqual(row["out_tokens"], 50)
            self.assertEqual(row["cache_read_tokens"], 10)
            self.assertEqual(row["cache_write_tokens"], 20)
            self.assertEqual(row["cost_usd"], 0.01)


if __name__ == "__main__":
    unittest.main()
