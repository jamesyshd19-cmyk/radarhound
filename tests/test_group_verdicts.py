"""A group of findings is one problem and needs one verdict (#34)."""

import shutil
import tempfile
import unittest
from pathlib import Path

from radarhound import feedback as feedback_mod
from radarhound import findings as findings_mod

from tests.test_backlog_tracked import _finding, _payload


def _record(fp, title):
    return {"fp": fp, "file": "a.py", "title": title, "body": "b",
            "severity": "Major", "status": "open", "history": [],
            "lessons": []}


class GroupVerdictTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="rh-test-group-"))
        self.addCleanup(shutil.rmtree, str(self.root), True)
        self.store_path = self.root / ".radarhound" / "findings.jsonl"
        findings_mod.save_store(self.store_path, {
            fp: _record(fp, fp) for fp in ("head", "m1", "m2", "alone")})
        shown = [
            {"fp": "head", "group": 1, "group_head": True},
            {"fp": "m1", "group": 1, "group_head": False},
            {"fp": "m2", "group": 1, "group_head": False},
            {"fp": "alone", "group": 2, "group_head": True},
        ]
        self.assertEqual(
            findings_mod.record_groups(self.store_path, shown), 1)

    def test_a_verdict_on_the_head_covers_the_group_once(self):
        item = feedback_mod.apply_verdict(
            self.root, "head", "fixed", "done")
        store = findings_mod.load_store(self.store_path)
        self.assertEqual(item["group_members"], ["m1", "m2"])
        for fp in ("head", "m1", "m2"):
            self.assertEqual(store[fp]["status"], "fixed", fp)
        self.assertEqual(store["m1"]["history"][-1]["group_head"], "head")
        self.assertEqual(store["alone"]["status"], "open")
        # One feedback item, so lessons and statistics count one problem.
        self.assertEqual(
            [entry["fp"] for entry in feedback_mod.load_feedback(self.root)],
            ["head"])

    def test_a_verdict_on_a_member_covers_only_that_member(self):
        feedback_mod.apply_verdict(self.root, "m1", "decline")
        store = findings_mod.load_store(self.store_path)
        self.assertEqual(store["m1"]["status"], "declined")
        self.assertEqual(store["head"]["status"], "open")
        self.assertEqual(store["m2"]["status"], "open")

    def test_a_later_review_that_splits_the_group_drops_the_members(self):
        findings_mod.record_groups(self.store_path, [
            {"fp": "head", "group": 1, "group_head": True},
            {"fp": "m1", "group": 2, "group_head": True}])
        store = findings_mod.load_store(self.store_path)
        self.assertNotIn("group_members", store["head"])


class VerdictListTest(unittest.TestCase):
    def test_one_line_per_group(self):
        head = _finding(title="Dialog measures the uncropped box")
        head.update(fp="aaa", group=1, group_head=True)
        twin = _finding(title="Same, in the export", line=8)
        twin.update(fp="bbb", group=1, group_head=False)
        alone = _finding(title="Other", line=20)
        alone.update(fp="ccc", group=2, group_head=True)
        _payload_obj, md = _payload([head, twin, alone])
        section = md.split("## Record your verdicts", 1)[1]
        self.assertIn("rh feedback aaa accept|decline|fixed", section)
        self.assertIn("Dialog measures the uncropped box (covers 1 similar)",
                      section)
        self.assertNotIn("rh feedback bbb", section)
        self.assertIn("rh feedback ccc", section)
        self.assertNotIn("Other (covers", section)

    def test_a_member_whose_head_is_not_shown_keeps_its_line(self):
        twin = _finding(title="Same, in the export")
        twin.update(fp="bbb", group=1, group_head=False)
        _payload_obj, md = _payload([twin])
        self.assertIn("rh feedback bbb", md.split("## Record your verdicts")[1])


if __name__ == "__main__":
    unittest.main()
