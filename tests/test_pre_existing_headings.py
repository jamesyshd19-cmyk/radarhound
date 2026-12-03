"""The severity headings count only what the change introduced."""

import unittest

from radarhound import output as output_mod
from radarhound.chunking import Chunk
from radarhound.router import Decision
from radarhound.scope import ChangedFile, Scope


def _finding(title, kind, origin, severity, **extra):
    finding = {
        "title": title, "kind": kind, "origin": origin,
        "severity": severity, "severity_raw": severity,
        "file": "tests/test_app.py" if kind == "test" else "app.py",
        "line_start": 7, "line_end": 7, "body": "Body.",
        "verdict": "CONFIRMED", "fp": "fp-" + title.replace(" ", "-"),
        "call": "separate task" if origin == "pre-existing" else "fix now",
    }
    finding.update(extra)
    return finding


def _render(findings, pre_existing="on"):
    scope = Scope(
        base_sha="b" * 40, head_sha="h" * 40, range_from="b" * 40,
        files=[ChangedFile(path="app.py", added=5, deleted=0, status="M")],
    )
    chunks = [Chunk(files=["app.py"], diff_lines=5)]
    payload = output_mod.build_payload(
        "r1", scope, Decision(review=True, depth="deep", reason="review: x"),
        chunks, findings, [], [], [], [],
        None, {"hunt": "fake", "verify": "fake"}, 1.0,
        status="reviewed", hunt_mode="sweep",
        pre_existing=pre_existing, pre_existing_config="mr",
    )
    return output_mod.render_markdown(payload, chunks, scope)


def _section(text, heading, until):
    return text.split(heading, 1)[1].split(until, 1)[0]


class PreExistingHeadingsTest(unittest.TestCase):
    def test_a_serious_pre_existing_test_finding_is_not_under_major(self):
        text = _render([
            _finding("Old cleanup leak", "test", "pre-existing", "Major"),
            _finding("Old code bug", "code", "pre-existing", "Major"),
        ])
        major = _section(text, "## Major", "## Minor")
        self.assertEqual(major.strip(), "(none)")
        pre = _section(text, "## Pre-existing (not from this change)",
                       "## Tests and docs")
        self.assertIn("- Major: Old cleanup leak (tests/test_app.py:7)", pre)
        self.assertIn("- Major: Old code bug (app.py:7)", pre)

    def test_an_introduced_test_finding_stays_under_major(self):
        text = _render([
            _finding("New test never asserts", "test", "introduced", "Major"),
        ])
        self.assertIn("New test never asserts",
                      _section(text, "## Major", "## Minor"))

    def test_a_group_with_one_introduced_member_stays_under_major(self):
        head = _finding("Leak in three tests", "test", "pre-existing", "Major",
                        group=1, group_head=True, group_severity="Major",
                        also=[{"title": "New leak", "origin": "introduced",
                               "severity": "Major",
                               "file": "tests/test_new.py", "line_start": 3}])
        text = _render([head])
        self.assertIn("Leak in three tests",
                      _section(text, "## Major", "## Minor"))

    def test_a_minor_pre_existing_test_finding_stays_in_tests_and_docs(self):
        text = _render([
            _finding("Weak assertion", "test", "pre-existing", "Minor"),
        ])
        pre = _section(text, "## Pre-existing (not from this change)",
                       "## Tests and docs")
        self.assertEqual(pre.strip(), "(none)")
        self.assertIn("Weak assertion (pre-existing)",
                      _section(text, "## Tests and docs", "## Still open"))

    def test_with_pre_existing_off_the_block_is_shown_in_full(self):
        text = _render(
            [_finding("Old cleanup leak", "test", "pre-existing", "Major")],
            pre_existing="off")
        self.assertEqual(_section(text, "## Major", "## Minor").strip(),
                         "(none)")
        pre = _section(text, "## Pre-existing (not from this change)",
                       "## Tests and docs")
        self.assertIn("### Major: Old cleanup leak (pre-existing)", pre)


if __name__ == "__main__":
    unittest.main()
