"""B31: tracked backlog findings, reverses-an-earlier-pass, verdict prompts."""

import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from radarhound import backlog as backlog_mod
from radarhound import cli as cli_mod
from radarhound import findings as findings_mod
from radarhound import output as output_mod


FIXTURE = """\
| # | Item | State |
|---|---|---|
| X50 | Cart merge keeps a floating residue line: the catalog merge stores `existingLine.quantity + qty` unrounded and deletes only on an exact `mergedQty == 0.0` (`CartViewModel.kt:~5629`) | App only |
| **31** | Know the project backlog | Open |
"""


def _finding(title="Null value written to store", line=2, name="a.py"):
    return {
        "severity": "Major",
        "category": "state bookkeeping",
        "file": name,
        "line_start": line,
        "line_end": line + 1,
        "title": title,
        "body": "It writes None.",
        "trigger": "Save None.",
        "evidence": ["%s:%d" % (name, line)],
        "verdict": "CONFIRMED",
    }


def _payload(findings, tracked=None):
    scope = SimpleNamespace(
        files=[SimpleNamespace(
            path="a.py", added=1, deleted=0, status="modified",
            old_path="")],
        head_sha="h" * 40, base_sha="b" * 40, range_from="b" * 40,
        incremental=False)
    decision = SimpleNamespace(review=True, depth="deep", reason="r")
    chunks = []
    payload = output_mod.build_payload(
        "rid1", scope, decision, chunks, findings, [], [], [], [],
        None, {"hunt": "?", "verify": "?"}, 1.0, tracked=tracked)
    return payload, output_mod.render_markdown(payload, chunks, scope)


@contextlib.contextmanager
def _chdir(path):
    old = os.getcwd()
    os.chdir(str(path))
    try:
        yield
    finally:
        os.chdir(old)


def _run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_mod.main(argv)
    return code, out.getvalue(), err.getvalue()


class LoadRowsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-b31-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_reads_ids_and_skips_header_and_separator(self):
        (self.tmp / "backlog.md").write_text(FIXTURE, encoding="utf-8")
        rows = backlog_mod.load_rows(self.tmp, ["backlog.md"])
        self.assertEqual([row["id"] for row in rows], ["X50", "31"])

    def test_missing_file_skipped_silently(self):
        self.assertEqual(backlog_mod.load_rows(self.tmp, ["nope.md"]), [])


class MatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-b31-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        (self.tmp / "backlog.md").write_text(FIXTURE, encoding="utf-8")
        self.rows = backlog_mod.load_rows(self.tmp, ["backlog.md"])

    def test_shared_identifiers_match_x50(self):
        finding = {
            "file": "app/.../CartLineItemContent.kt",
            "title": "Return highlight has no noise bound",
            "body": ("the catalog merge computes "
                     "`existingLine.quantity + qty` and only an exact "
                     "`mergedQty == 0.0` deletes the line"),
            "trigger": "",
        }
        self.assertEqual(backlog_mod.match(finding, self.rows, 2), "X50")

    def test_file_stem_only_is_none(self):
        rows = [{"id": "S1", "file": "b.md", "text": "`FooBar` widget"}]
        finding = {
            "file": "app/FooBar.kt",
            "title": "plain words here",
            "body": "nothing code like at all",
            "trigger": "",
        }
        self.assertIsNone(backlog_mod.match(finding, rows, 2))
        self.assertIsNone(backlog_mod.match(finding, rows, 1))

    def test_empty_rows_is_none(self):
        finding = {
            "file": "app/.../CartLineItemContent.kt",
            "title": "Return highlight has no noise bound",
            "body": "the catalog merge computes `existingLine.quantity`",
            "trigger": "",
        }
        self.assertIsNone(backlog_mod.match(finding, [], 2))


class ReversesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-b31-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.store = self.tmp / "findings.jsonl"
        lines = ["line %d" % number for number in range(1, 101)]
        (self.tmp / "F").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _fix_first(self):
        out = findings_mod.apply_review(
            self.store, "r1", [_finding(title="Old ask", line=56, name="F")],
            ["F"], self.tmp)
        fp = out["findings"][0]["fp"]
        store = findings_mod.load_store(self.store)
        store[fp]["status"] = "fixed"
        findings_mod.save_store(self.store, store)
        return fp

    def test_nearby_new_finding_reverses(self):
        old_fp = self._fix_first()
        new = _finding(title="New different ask", line=59, name="F")
        out = findings_mod.apply_review(
            self.store, "r2", [new], ["F"], self.tmp,
            carry_from=None, earlier_reviews={"r1"})
        reverses = out["findings"][0].get("reverses")
        self.assertEqual(
            reverses, [{"fp": old_fp, "title": "Old ask", "review": "r1"}])
        store = findings_mod.load_store(self.store)
        record = store[out["findings"][0]["fp"]]
        self.assertEqual(record["reverses"], [old_fp])

    def test_far_line_is_none(self):
        self._fix_first()
        new = _finding(title="New different ask", line=90, name="F")
        out = findings_mod.apply_review(
            self.store, "r2", [new], ["F"], self.tmp,
            carry_from=None, earlier_reviews={"r1"})
        self.assertIsNone(out["findings"][0].get("reverses"))

    def test_no_earlier_reviews_is_none(self):
        self._fix_first()
        new = _finding(title="New different ask", line=59, name="F")
        out = findings_mod.apply_review(
            self.store, "r2", [new], ["F"], self.tmp,
            carry_from=None, earlier_reviews=None)
        self.assertIsNone(out["findings"][0].get("reverses"))


class OutputTest(unittest.TestCase):
    def test_tracked_section_line(self):
        finding = _finding(title="Residue line")
        finding["fp"] = "abc123"
        finding["tracked_row"] = "X50"
        _payload_text, md = _payload([], tracked=[finding])
        self.assertIn("## Tracked in the backlog", md)
        self.assertIn("- Residue line (a.py:2) -> backlog X50", md)

    def test_reverses_with_tracked_root(self):
        finding = _finding(title="No bound now")
        finding["fp"] = "def456"
        finding["tracked_row"] = "X50"
        finding["reverses"] = [
            {"fp": "abc123", "title": "Add a bound", "review": "r1"}]
        _payload_text, md = _payload([finding])
        self.assertIn(
            "Reverses: the earlier pass's finding abc123 "
            "\"Add a bound\" (review r1); the asks conflict. "
            "Root: backlog X50.", md)

    def test_tracked_reverses_suffix(self):
        finding = _finding(title="Residue line")
        finding["fp"] = "def456"
        finding["tracked_row"] = "X50"
        finding["reverses"] = [
            {"fp": "abc123", "title": "Add a bound", "review": "r1"}]
        _payload_text, md = _payload([], tracked=[finding])
        self.assertIn(
            "- Residue line (a.py:2) -> backlog X50; "
            "reverses abc123, root backlog X50", md)

    def test_record_your_verdicts_line(self):
        finding = _finding(title="Residue line")
        finding["fp"] = "abc123"
        _payload_text, md = _payload([finding])
        self.assertIn("## Record your verdicts", md)
        self.assertIn(
            "rh feedback abc123 accept|decline|fixed "
            "--reason \"...\"   # Major: Residue line", md)


class FrontmatterQuoteGuardTest(unittest.TestCase):
    """Pin: every installed frontmatter value starting with ``[`` or ``{``.

    Green at the base by design: ``slash._render`` already quotes every
    value, so this guards the shape instead of pinning the change.
    """

    def setUp(self):
        self.shadow = Path(
            tempfile.mkdtemp(prefix="rh-test-b31-slash-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.shadow), True)
        self.cmds = Path(
            tempfile.mkdtemp(prefix="rh-test-b31-cmds-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.cmds), True)

    def test_bracket_values_are_quoted(self):
        conf_dir = self.shadow / ".radarhound"
        conf_dir.mkdir(parents=True, exist_ok=True)
        (conf_dir / "config.toml").write_text(
            'report_mode = "hound"  # mode help\n', encoding="utf-8")
        with _chdir(self.shadow):
            code, _out, _err = _run_cli(
                ["slash", "install", "--dir", str(self.cmds)])
        self.assertEqual(code, 0)
        checked = 0
        for path in sorted(self.cmds.glob("rh-*.md")):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0].strip(), "---")
            end = next(
                index for index, line in enumerate(lines[1:], 1)
                if line.strip() == "---")
            for line in lines[1:end]:
                self.assertIn(":", line)
                _key, value = line.split(":", 1)
                value = value.strip()
                if value.startswith("[") or value.startswith("{"):
                    self.fail(
                        "%s frontmatter value not quoted: %s" % (path, line))
                checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
