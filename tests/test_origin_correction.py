"""Code the change added is never filed as pre-existing (#41)."""

import unittest
from types import SimpleNamespace

from radarhound import findings as findings_mod
from radarhound import output as output_mod

DIFF = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,4 +1,6 @@
 one
-two
+TWO
+three
 four
@@ -10,2 +12,3 @@ def f():
 ten
+eleven
 twelve
\ No newline at end of file
"""


def _scope():
    return SimpleNamespace(files=[
        SimpleNamespace(path="a.py", status="M"),
        SimpleNamespace(path="new.py", status="A"),
    ])


class AddedLinesTest(unittest.TestCase):
    def test_new_side_numbers_of_added_lines(self):
        self.assertEqual(findings_mod.added_lines(DIFF), {2, 3, 13})
        self.assertEqual(findings_mod.added_lines(""), set())


class CorrectOriginsTest(unittest.TestCase):
    def _finding(self, path, start, end, origin="pre-existing"):
        return {"file": path, "line_start": start, "line_end": end,
                "origin": origin}

    def test_new_file_and_added_lines_are_introduced(self):
        new_file = self._finding("new.py", 40, 43)
        added = self._finding("a.py", 2, 3)
        mixed = self._finding("a.py", 3, 4)
        old = self._finding("a.py", 1, 1)
        worsened = self._finding("new.py", 1, 1, origin="worsened")
        count = findings_mod.correct_origins(
            [new_file, added, mixed, old, worsened], _scope(),
            {"a.py": DIFF})
        self.assertEqual(count, 2)
        self.assertEqual(new_file["origin"], "introduced")
        self.assertIn("file is new", new_file["origin_corrected"])
        self.assertEqual(added["origin"], "introduced")
        self.assertIn("every line it cites", added["origin_corrected"])
        # A finding that also cites old lines keeps the verifier's word.
        self.assertEqual(mixed["origin"], "pre-existing")
        self.assertEqual(old["origin"], "pre-existing")
        self.assertEqual(worsened["origin"], "worsened")
        self.assertFalse(output_mod._head_is_preexisting(new_file))

    def test_the_call_line_says_why(self):
        finding = self._finding("new.py", 1, 1)
        findings_mod.correct_origins([finding], _scope(), {})
        self.assertIn("introduced (not pre-existing: the file is new in "
                      "this change)", output_mod._call_line(finding))


if __name__ == "__main__":
    unittest.main()
