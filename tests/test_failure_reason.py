"""An incomplete review says why its engine calls failed (#54)."""

import json
import tempfile
import unittest
from pathlib import Path

from radarhound import budget as budget_mod
from radarhound import calllog as calllog_mod
from radarhound.engines import EngineResult, failure_reason


class FailureReasonTest(unittest.TestCase):
    def test_each_kind_of_failure_has_a_reason(self):
        timeout = EngineResult(text="", rc=124, stderr_tail="killed\n")
        crashed = EngineResult(text="", rc=2,
                               stderr_tail="loading\nError: 429 rate limit\n\n")
        empty = EngineResult(text="  ", rc=0)
        fine = EngineResult(text="answer", rc=0)
        self.assertEqual(failure_reason(timeout), "timed out: killed")
        self.assertEqual(failure_reason(crashed), "exit 2: Error: 429 rate limit")
        self.assertEqual(failure_reason(empty), "empty answer")
        self.assertIsNone(failure_reason(fine))
        self.assertEqual(failure_reason(None, 1, ""), "exit 1")
        long_line = EngineResult(text="", rc=1, stderr_tail="x" * 500)
        self.assertLessEqual(len(failure_reason(long_line)), 210)


class BudgetLastFailureTest(unittest.TestCase):
    def test_the_streak_stop_names_the_last_error(self):
        budget = budget_mod.Budget(max_calls=40, max_minutes=30,
                                   fail_streak_limit=2)
        budget.note_outcome(1, 0, error="exit 1: first")
        budget.note_outcome(2, 0, error="exit 2: Error: 429 rate limit")
        self.assertEqual(
            budget.check(0),
            "engine failing: 2 calls in a row failed; last: exit 2: "
            "Error: 429 rate limit")

    def test_no_error_keeps_the_old_text(self):
        budget = budget_mod.Budget(max_calls=40, max_minutes=30,
                                   fail_streak_limit=1)
        budget.note_outcome(1, 0)
        self.assertEqual(budget.check(0),
                         "engine failing: 1 calls in a row failed")


class CallLogErrorTest(unittest.TestCase):
    def test_a_failed_call_records_its_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calls.jsonl"
            calllog_mod.record(
                path, engine="e", model=None, effort=None, tools="none",
                seconds=1.0, rc=124, task_chars=1, answer_chars=0,
                review_id="r", pass_name="hunt", error="timed out")
            calllog_mod.record(
                path, engine="e", model=None, effort=None, tools="none",
                seconds=1.0, rc=0, task_chars=1, answer_chars=3,
                review_id="r", pass_name="hunt")
            rows = [json.loads(line) for line in
                    path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[0]["error"], "timed out")
        self.assertNotIn("error", rows[1])


class IncompleteWarningHintTest(unittest.TestCase):
    def test_an_engine_failing_stop_says_to_run_again(self):
        from radarhound import output as output_mod
        original = output_mod.incomplete_summary
        output_mod.incomplete_summary = lambda record: (
            3, 9, "questions",
            "engine failing: 3 calls in a row failed; last: timed out", 0)
        try:
            line = output_mod.incomplete_warning({})
        finally:
            output_mod.incomplete_summary = original
        self.assertIn("last: timed out", line)
        self.assertIn("run the review again", line)


if __name__ == "__main__":
    unittest.main()
