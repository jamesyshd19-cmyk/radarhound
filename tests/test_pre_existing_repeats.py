"""B35a: pre-existing repeats logged once; test/doc notes are not fix now.

T1 covers ``append_pre_existing_md`` repeat marking. T2/T3
cover the pre-existing-on render split and the ``pre_existing_repeats``
payload count. T4/T5/T7/T8 cover the ``note`` call for ``test``/``doc``
kinds, the headline notes suffix, the structure-pin fix-now exception
and ``_call_line``. T6 belongs to B35b; the numbering is kept
so the reports line up.
"""

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from radarhound import findings as findings_mod
from radarhound import output as output_mod
from radarhound import review as review_mod


def _scope():
    return SimpleNamespace(
        files=[SimpleNamespace(
            path="a.py", added=1, deleted=0, status="modified",
            old_path="")],
        head_sha="h" * 40, base_sha="b" * 40, range_from="b" * 40,
        incremental=False)


def _decision():
    return SimpleNamespace(review=True, depth="deep", reason="r")


def _payload(findings, pre_existing=None):
    payload = output_mod.build_payload(
        "rid1", _scope(), _decision(), [], findings, [], [], [], [],
        None, {"hunt": "?", "verify": "?"}, 1.0,
        pre_existing=pre_existing)
    return payload, output_mod.render_markdown(payload, [], _scope())


def _code_head(title="Old bug", severity="Major", line=10, **extra):
    finding = {
        "severity": severity,
        "severity_raw": severity,
        "file": "a.py",
        "line_start": line,
        "line_end": line,
        "title": title,
        "body": "body",
        "trigger": "trigger",
        "verdict": "CONFIRMED",
        "origin": "pre-existing",
        "kind": "code",
        "call": "separate task",
    }
    finding.update(extra)
    return finding


class RepeatAppendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-b35a-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_repeat_gets_repeat_of_and_new_fp_appended(self):
        pre_dir = self.tmp / ".radarhound"
        pre_dir.mkdir(parents=True, exist_ok=True)
        (pre_dir / "pre-existing.md").write_text(
            "## r1 (a..b)\n\n### Critical: Old bug\n\na.py:10\n\n"
            "Trigger: t\n\nfp: F1\n",
            encoding="utf-8")
        old = _code_head(title="Old bug", severity="Critical", line=10,
                         fp="F1")
        new = _code_head(title="New bug", severity="Major", line=20,
                         fp="F2")
        added = review_mod.append_pre_existing_md(
            self.tmp, "r2", "a..b", [old, new], self.tmp)
        self.assertEqual(added, 1)
        self.assertEqual(old.get("repeat_of"), "r1")
        self.assertNotIn("repeat_of", new)
        text = (pre_dir / "pre-existing.md").read_text(encoding="utf-8")
        self.assertIn("## r2", text)
        self.assertIn("fp: F2", text)
        self.assertEqual(text.count("fp: F1"), 1)


class RepeatRenderTest(unittest.TestCase):
    def test_repeats_collapsed_to_already_logged_line(self):
        old = _code_head(title="Old bug", severity="Critical", line=10,
                         fp="F1", repeat_of="r1")
        new = _code_head(title="New bug", severity="Major", line=20,
                         fp="F2")
        _payload_obj, md = _payload([old, new], pre_existing="on")
        self.assertIn("- Major: New bug (a.py:20)", md)
        self.assertIn(
            "Already logged (1): 1 Critical, 0 Major, 0 Minor, "
            "first seen in r1", md)
        self.assertNotIn("Old bug (a.py:10)", md)
        self.assertIn("Full text: .radarhound/pre-existing.md", md)


class RepeatPayloadTest(unittest.TestCase):
    def test_json_keeps_repeat_and_count(self):
        old = _code_head(title="Old bug", severity="Critical", line=10,
                         fp="F1", repeat_of="r1")
        new = _code_head(title="New bug", severity="Major", line=20,
                         fp="F2")
        payload, _md = _payload([old, new], pre_existing="on")
        self.assertEqual(len(payload["findings"]), 2)
        kept = [item for item in payload["findings"]
                if item.get("fp") == "F1"]
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0].get("repeat_of"), "r1")
        self.assertEqual(payload.get("pre_existing_repeats"), 1)


class ProposeCallNoteTest(unittest.TestCase):
    def test_test_and_doc_kinds_are_notes(self):
        self.assertEqual(
            findings_mod.propose_call(
                {"kind": "test", "visible": False, "origin": "introduced",
                 "stakes": "none", "likelihood": "common"}),
            "note")
        self.assertEqual(
            findings_mod.propose_call(
                {"kind": "doc", "visible": False, "origin": "introduced",
                 "stakes": "none", "likelihood": "common"}),
            "note")


class HeadlineNotesTest(unittest.TestCase):
    def test_two_notes_suffix(self):
        notes = [
            {"severity": "Major", "severity_raw": "Major", "file": "t.py",
             "line_start": 1, "title": "n1", "origin": "introduced",
             "kind": "test", "call": "note"},
            {"severity": "Minor", "severity_raw": "Minor", "file": "d.md",
             "line_start": 2, "title": "n2", "origin": "introduced",
             "kind": "doc", "call": "note"},
        ]
        _payload_obj, md = _payload(notes)
        self.assertIn(
            "Proposed: 0 fix now, 0 lean, 0 separate task, 2 notes", md)

    def test_no_notes_headline_unchanged(self):
        _payload_obj, md = _payload([])
        self.assertIn("Proposed: 0 fix now, 0 lean, 0 separate task", md)
        self.assertNotIn("notes", md)


class StructurePinHeadlineTest(unittest.TestCase):
    def test_structure_pin_counts_as_fix_now(self):
        pin = {"severity": "Major", "severity_raw": "Major",
               "file": "tests/test_x.py", "line_start": 3,
               "title": "Source-text test will fail", "origin": "introduced",
               "kind": "test", "call": "fix now", "structure_pin": True}
        _payload_obj, md = _payload([pin])
        self.assertIn("Proposed: 1 fix now, 0 lean, 0 separate task", md)


class CallLineNoteTest(unittest.TestCase):
    def test_call_line_shows_note_and_renders(self):
        line = output_mod._call_line({"call": "note"})
        self.assertIsNotNone(line)
        self.assertIn("note", line)
        note = {"severity": "Major", "severity_raw": "Major",
                "file": "t.py", "line_start": 1, "title": "n1",
                "origin": "introduced", "kind": "test", "call": "note"}
        _payload_obj, md = _payload([note])
        self.assertIn("note", md)


if __name__ == "__main__":
    unittest.main()
