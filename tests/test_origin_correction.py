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


class ReviewFindingsTest(unittest.TestCase):
    """What the self-review of #52 found."""

    def test_an_added_line_that_starts_with_plus_plus(self):
        diff = "--- a/x\n+++ b/x\n@@ -1,2 +1,4 @@\n a\n++++x\n+b\n c\n"
        self.assertEqual(findings_mod.added_lines(diff), {2, 3})

    def test_a_form_feed_inside_a_line_does_not_split_it(self):
        diff = "@@ -1,1 +1,3 @@\n a\n+foo\x0cbar\n+next\n"
        self.assertEqual(findings_mod.added_lines(diff), {2, 3})

    def test_renamed_and_possibly_moved_files_keep_the_verifier_word(self):
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="helpers.py", status="R", old_path="utils.py"),
            SimpleNamespace(path="new.py", status="A", old_path=None),
            SimpleNamespace(path="old.py", status="D", old_path=None),
        ])
        renamed = {"file": "helpers.py", "line_start": 1, "line_end": 1,
                   "origin": "pre-existing"}
        maybe_moved = {"file": "new.py", "line_start": 1, "line_end": 1,
                       "origin": "pre-existing"}
        whole = "@@ -0,0 +1,2 @@\n+a\n+b\n"
        # new.py carries the lines deleted with old.py: a move.
        gone = "@@ -1,2 +0,0 @@\n-a\n-b\n"
        self.assertEqual(findings_mod.correct_origins(
            [renamed, maybe_moved], scope,
            {"helpers.py": whole, "new.py": whole, "old.py": gone}), 0)
        self.assertEqual(renamed["origin"], "pre-existing")
        self.assertEqual(maybe_moved["origin"], "pre-existing")

    def test_an_unrelated_deletion_does_not_stop_the_correction(self):
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="new.py", status="A", old_path=None),
            SimpleNamespace(path="old_cfg.py", status="D", old_path=None),
        ])
        finding = {"file": "new.py", "line_start": 1, "line_end": 1,
                   "origin": "pre-existing"}
        diffs = {"new.py": "@@ -0,0 +1,2 @@" + chr(10) + "+fresh()" + chr(10)
                 + "+more()" + chr(10),
                 "old_cfg.py": "@@ -1,2 +0,0 @@" + chr(10) + "-KEY = 1"
                 + chr(10) + "-OTHER = 2" + chr(10)}
        self.assertEqual(findings_mod.correct_origins(
            [finding], scope, diffs), 1)
        self.assertEqual(finding["origin"], "introduced")

    def test_lines_carried_over_from_a_deleted_file_stay_old(self):
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="new.py", status="A", old_path=None),
            SimpleNamespace(path="old.py", status="D", old_path=None),
        ])
        # new.py is mostly new, but line 1 is copied from old.py, and both
        # files end a function with the same short "return None".
        diffs = {"new.py": "@@ -0,0 +1,8 @@\n+total = compute_total(cart)\n"
                           "+def fresh_helper(order):\n"
                           "+    order.mark_paid(now=True)\n"
                           "+    return None\n+tail()\n+more()\n"
                           "+again()\n+last()\n",
                 "old.py": "@@ -1,2 +0,0 @@\n-total = compute_total(cart)\n"
                           "-    return None\n"}
        carried = {"file": "new.py", "line_start": 1, "line_end": 1,
                   "origin": "pre-existing"}
        fresh = {"file": "new.py", "line_start": 2, "line_end": 4,
                 "origin": "pre-existing"}
        self.assertEqual(findings_mod.correct_origins(
            [carried, fresh], scope, diffs), 1)
        self.assertEqual(carried["origin"], "pre-existing")
        # One shared short line does not make a new function old code.
        self.assertEqual(fresh["origin"], "introduced")

    def test_short_lines_alone_still_count_and_half_is_not_most(self):
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="new.py", status="A", old_path=None),
            SimpleNamespace(path="old.py", status="D", old_path=None),
        ])
        body = ["x = a / b", "first_new_line()", "total = compute_total(cart)",
                "f1()", "f2()", "f3()", "f4()", "f5()", "f6()", "f7()"]
        diffs = {"new.py": "@@ -0,0 +1,10 @@\n"
                           + "".join("+" + line + "\n" for line in body),
                 "old.py": "@@ -1,2 +0,0 @@\n-x = a / b\n"
                           "-total = compute_total(cart)\n"}
        # Only short lines cited, and the one cited was deleted: old code.
        short = {"file": "new.py", "line_start": 1, "line_end": 1,
                 "origin": "pre-existing"}
        # Two long lines cited, one carried over: half is not most.
        half = {"file": "new.py", "line_start": 2, "line_end": 3,
                "origin": "pre-existing"}
        self.assertEqual(findings_mod.correct_origins(
            [short, half], scope, diffs), 1)
        self.assertEqual(short["origin"], "pre-existing")
        self.assertEqual(half["origin"], "introduced")

    def test_the_carried_over_check_does_not_break_later_findings(self):
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="new.py", status="A", old_path=None),
            SimpleNamespace(path="old.py", status="D", old_path=None),
            SimpleNamespace(path="a.py", status="M", old_path=None),
        ])
        diffs = {"new.py": "@@ -0,0 +1,4 @@\n+fresh_one()\n+fresh_two()\n"
                           "+fresh_three()\n+fresh_four()\n",
                 "old.py": "@@ -1,1 +0,0 @@\n-gone_for_good()\n",
                 "a.py": DIFF}
        first = {"file": "new.py", "line_start": 1, "line_end": 1,
                 "origin": "pre-existing"}
        second = {"file": "a.py", "line_start": 2, "line_end": 3,
                  "origin": "pre-existing"}
        self.assertEqual(findings_mod.correct_origins(
            [first, second], scope, diffs), 2)
        self.assertEqual(second["origin"], "introduced")

    def test_a_huge_line_range_is_not_expanded(self):
        finding = {"file": "a.py", "line_start": 5, "line_end": 10 ** 9,
                   "origin": "pre-existing"}
        self.assertEqual(findings_mod.correct_origins(
            [finding], _scope(), {"a.py": DIFF}), 0)


class UncausedTest(unittest.TestCase):
    """Old code is not filed as introduced (#41, the other half)."""

    def _finding(self, origin, cause, path="status_card.py"):
        finding = {"file": path, "line_start": 1, "line_end": 1,
                   "origin": origin}
        if cause is not None:
            finding["cause"] = cause
        return finding

    def test_an_untouched_file_with_no_or_an_untouched_cause_is_old(self):
        # The finding's file (status_card.py) is not in the change.
        none = self._finding("introduced", "none")
        elsewhere = self._finding("worsened", "runner/queue.py:40")
        inside = self._finding("introduced", "a.py:2")
        forms = [self._finding("introduced", cause) for cause in (
            "b/new.py:3", "a.py:12:5", "a.py#L12", "a.py:12–15",
            "/home/me/clone/a.py:4", "a.py (line 2)")]
        unanswered = self._finding("introduced", None)
        count = findings_mod.correct_origins(
            [none, elsewhere, inside, unanswered] + forms, _scope(),
            {"a.py": DIFF})
        self.assertEqual(count, 2)
        self.assertEqual(none["origin"], "pre-existing")
        self.assertIn("no changed line", none["origin_corrected"])
        self.assertEqual(elsewhere["origin"], "pre-existing")
        self.assertEqual(elsewhere["origin_was"], "worsened")
        self.assertIn("runner/queue.py:40", elsewhere["origin_corrected"])
        for kept in [inside, unanswered] + forms:
            self.assertEqual(kept["origin"], "introduced", kept.get("cause"))
        self.assertIn("pre-existing (not worsened: its cause",
                      output_mod._call_line(elsewhere))
        self.assertIn("introduced (cause a.py:2)",
                      output_mod._call_line(inside))

    def test_a_finding_in_a_changed_or_new_file_keeps_its_word(self):
        # A deleted guard has no added line to name; a new file is new.
        changed = self._finding("worsened", "none", path="a.py")
        new = self._finding("introduced", "none", path="new.py")
        far = self._finding("introduced", "other.py:9", path="new.py")
        self.assertEqual(findings_mod.correct_origins(
            [changed, new, far], _scope(), {"a.py": DIFF}), 0)
        self.assertEqual(changed["origin"], "worsened")
        self.assertEqual(new["origin"], "introduced")
        self.assertEqual(far["origin"], "introduced")

    def test_review_round_two_forms(self):
        # A relative path in a folder is not the changed root file.
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="utils.py", status="M", old_path=None),
            SimpleNamespace(path="a.py", status="M", old_path=None),
        ])
        nested = self._finding("introduced", "none", path="pkg/utils.py")
        quoted = [self._finding("introduced", cause, path="lib/x.py")
                  for cause in ("`a.py:3`", "a.py:L3", "a.py:+3",
                                "a.py, line 3", "(a.py:3)")]
        self.assertEqual(findings_mod.correct_origins(
            [nested] + quoted, scope, {}), 1)
        self.assertEqual(nested["origin"], "pre-existing")
        for kept in quoted:
            self.assertEqual(kept["origin"], "introduced", kept["cause"])

    def test_review_round_three_forms(self):
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="app/(auth)/page.tsx", status="M",
                            old_path=None),
            SimpleNamespace(path="src/a.py", status="M", old_path=None),
        ])
        group = self._finding("introduced", "app/(auth)/page.tsx:3",
                              path="lib/session.ts")
        prose = self._finding("introduced", "the guard removed at src/a.py:3",
                              path="lib/session.ts")
        far = self._finding("introduced", "lib/other.ts:4",
                            path="lib/session.ts")
        self.assertEqual(findings_mod.correct_origins(
            [group, prose, far], scope, {}), 1)
        self.assertEqual(group["origin"], "introduced")
        self.assertEqual(prose["origin"], "introduced")
        self.assertEqual(far["origin"], "pre-existing")

    def test_review_round_four_forms(self):
        scope = SimpleNamespace(files=[
            SimpleNamespace(path="a.py", status="M", old_path=None),
        ])
        data = self._finding("introduced", "lib/data.py:4", path="lib/s.ts")
        self.assertEqual(findings_mod.correct_origins([data], scope, {}), 1)
        self.assertEqual(data["origin"], "pre-existing")
        from radarhound.passes import verify as verify_mod
        for named in ("null-safety.ts:4", "none-shall-pass.py:1"):
            self.assertEqual(verify_mod._norm_cause(named), named)
        self.assertEqual(verify_mod._norm_cause("none - guard deleted"),
                         "none")
        vague = [self._finding("introduced", cause, path="lib/s.ts")
                 for cause in ("unknown", "N.A.", "—", "see above",
                               "unknown/unclear", "N/A - not applicable",
                               "lib/.env", "N.A (not applicable)",
                               "N.A, no line")]
        root = self._finding("introduced", "other.py:3", path="lib/s.ts")
        self.assertEqual(findings_mod.correct_origins(
            vague + [root], scope, {}), 1)
        for kept in vague:
            self.assertEqual(kept["origin"], "introduced", kept["cause"])
        self.assertEqual(root["origin"], "pre-existing")

    def test_an_incremental_scope_is_skipped(self):
        scope = _scope()
        scope.incremental = True
        elsewhere = self._finding("introduced", "earlier.py:5")
        none = self._finding("introduced", "none")
        self.assertEqual(findings_mod.correct_origins(
            [elsewhere, none], scope, {"a.py": DIFF}), 0)
        self.assertEqual(elsewhere["origin"], "introduced")
        self.assertEqual(none["origin"], "introduced")


class VerifyCauseTest(unittest.TestCase):
    def test_cause_is_parsed_and_kept(self):
        from radarhound.passes import verify as verify_mod
        text = ('{"index":0,"verdict":"CONFIRMED","why":"x","evidence":[],'
                '"origin":"introduced","cause":"src\\\\a.py:3"}\n'
                '{"index":1,"verdict":"CONFIRMED","why":"y","evidence":[],'
                '"origin":"worsened","cause":""}\n'
                '{"index":2,"verdict":"CONFIRMED","why":"z","evidence":[],'
                '"origin":"introduced"}\n'
                '{"index":3,"verdict":"CONFIRMED","why":"w","evidence":[],'
                '"origin":"introduced","cause":"None"}\n')
        verdicts = verify_mod.parse_verdicts(text, 4)
        # A blank cause is no answer; only an explicit none is "none".
        self.assertEqual([v["cause"] for v in verdicts],
                         ["src/a.py:3", None, None, "none"])
        for said in ("None.", "none (the guard was deleted)", "`none`"):
            self.assertEqual(verify_mod._norm_cause(said), "none", said)
        # A placeholder is no answer, which keeps the verifier's origin.
        for placeholder in ("N/A", "null", "-", "``", "N.A", "n.a.", "NA",
                            "unknown", "TBD", "?"):
            self.assertIsNone(verify_mod._norm_cause(placeholder), placeholder)
        for named in ("nonexistent.py:3", "null check removed at src/a.py:3",
                      "none_of_these.py:2"):
            self.assertEqual(verify_mod._norm_cause(named), named)
        self.assertEqual(verify_mod._norm_cause("none: guard deleted"), "none")
        kind, clean = verify_mod._split_verdict({"file": "a.py"}, verdicts[0])
        self.assertEqual(clean["cause"], "src/a.py:3")
        kind, clean = verify_mod._split_verdict({"file": "a.py"}, verdicts[2])
        self.assertNotIn("cause", clean)
        self.assertIn('"cause":"path:line"', verify_mod.VERDICT_INSTRUCTION)


if __name__ == "__main__":
    unittest.main()
