"""#123: the header says how many findings sit under another heading."""

import unittest

from tests.test_backlog_tracked import _payload


def _f(title, **extra):
    item = {"severity": "Minor", "category": "logic", "file": "a.py",
            "line_start": 1, "line_end": 1, "title": title, "body": "b",
            "trigger": "t", "evidence": ["a.py:1"], "verdict": "CONFIRMED",
            "call": "fix now", "fp": title}
    item.update(extra)
    return item


class HeaderGroupedCountTest(unittest.TestCase):
    def _proposed(self, findings):
        _payload_obj, md = _payload(findings)
        return next(line for line in md.splitlines()
                    if line.startswith("Proposed:"))

    def test_no_groups_keeps_the_plain_counts(self):
        line = self._proposed([_f("A"), _f("B")])
        self.assertEqual(line, "Proposed: 2 fix now, 0 lean, 0 separate task")

    def test_grouped_findings_are_counted_in_words(self):
        line = self._proposed([
            _f("A", group=1, group_head=True),
            _f("B", group=1, group_head=False),
            _f("C", group=1, group_head=False),
            _f("D")])
        self.assertIn("Proposed: 2 fix now", line)
        self.assertTrue(line.endswith(
            "(counted per heading; 2 more findings are listed as \"Also:\" "
            "under their group's heading)"), line)

    def test_one_grouped_finding(self):
        line = self._proposed([_f("A", group=1, group_head=True),
                               _f("B", group=1, group_head=False)])
        self.assertIn("1 more finding is listed", line)


if __name__ == "__main__":
    unittest.main()
