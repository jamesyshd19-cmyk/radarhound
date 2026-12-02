"""Findings B2: lessons recorded and merged as a union on recur."""

import shutil
import tempfile
import unittest
from pathlib import Path

from radarhound import findings as findings_mod


def _finding(lessons, title="Stale cache key reused"):
    return {
        "severity": "Major",
        "category": "state bookkeeping",
        "file": "a.py",
        "line_start": 2,
        "line_end": 3,
        "title": title,
        "body": "The key is not invalidated.",
        "trigger": "Save twice.",
        "evidence": ["a.py:2"],
        "lessons": list(lessons),
    }


class FindingsLessonsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-fless-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.store = self.tmp / "findings.jsonl"
        (self.tmp / "a.py").write_text(
            "one\ntwo target\nthree\n", encoding="utf-8")

    def test_new_finding_stores_lessons(self):
        out = findings_mod.apply_review(
            self.store, "r1", [_finding(["L1"])], ["a.py"], self.tmp)
        self.assertEqual(out["findings"][0]["lessons"], ["L1"])
        stored = findings_mod.load_store(self.store)
        record = next(iter(stored.values()))
        self.assertEqual(record["lessons"], ["L1"])

    def test_recurring_finding_merges_union(self):
        first = findings_mod.apply_review(
            self.store, "r1", [_finding(["L1"])], ["a.py"], self.tmp)
        fp = first["findings"][0]["fp"]
        out = findings_mod.apply_review(
            self.store, "r2", [_finding(["L2"])], ["a.py"], self.tmp)
        self.assertEqual(out["findings"][0]["lessons"], ["L1", "L2"])
        stored = findings_mod.load_store(self.store)
        self.assertEqual(stored[fp]["lessons"], ["L1", "L2"])

    def test_finding_without_lessons_defaults_empty(self):
        finding = _finding([])
        del finding["lessons"]
        out = findings_mod.apply_review(
            self.store, "r1", [finding], ["a.py"], self.tmp)
        self.assertEqual(out["findings"][0]["lessons"], [])


if __name__ == "__main__":
    unittest.main()
