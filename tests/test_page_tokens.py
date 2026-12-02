"""B36b: the ``rh page`` runs table shows each review's tokens.

T1-T8, using the harness rows from
"Harness": ``tests/test_page.py`` fixtures (``_payload`` builder, then
``build_page``), with ``payload["tokens"]`` set on the returned dict.
Each test fails on 67c2c33 (no tokens column there) as noted per test.
"""

import shutil
import unittest

from radarhound import page as page_mod

try:
    from tests.test_page import _payload, _workdir, _write_review
except ImportError:  # pragma: no cover - pytest inserts tests/ on sys.path
    from test_page import _payload, _workdir, _write_review


def _row_slice(html, rid):
    """Return the ``<tr ...>...</tr>`` slice of the row showing ``rid``."""
    start = html.rfind("<tr", 0, html.index(rid))
    end = html.index("</tr>", start)
    return html[start:end]


def _totals_sentence(html):
    """Return the ``<p>Totals ...</p>`` slice of the page."""
    start = html.index("Totals over the rows shown")
    end = html.index("</p>", start)
    return html[start:end]


class TokensCellTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36b-cell-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_b36b_t1_tokens_column_and_cost_cell(self):
        # Red on base: 67c2c33 has no tokens column, so neither substring exists.
        payload = _payload("r1")
        payload["tokens"] = {"in": 612340, "out": 23950,
                             "cost_usd": 1.84, "calls_with_usage": 9,
                             "calls": 9}
        _write_review(self.tmp, "2026-01-01t00", payload)
        html = page_mod.build_page(self.tmp)
        self.assertIn("<th>tokens</th>", html)
        self.assertIn("in 612,340 / out 23,950, $1.84", html)

    def test_b36b_t2_missing_tokens_and_missing_cost(self):
        # Red on base: the `in N / out N</td>` cell does not exist on 67c2c33.
        _write_review(self.tmp, "2026-01-01t00", _payload("t2-a"))
        payload = _payload("t2-b")
        payload["tokens"] = {"in": 1500, "out": 75}
        _write_review(self.tmp, "2026-01-02t00", payload)
        html = page_mod.build_page(self.tmp)  # must not raise
        self.assertIn("in 1,500 / out 75</td>", html)
        self.assertNotIn(", $", _row_slice(html, "t2-b"))

    def test_b36b_t5_list_tokens_renders_empty_cell(self):
        # Red on base: `<th>tokens</th>` does not exist on 67c2c33.
        payload = _payload("t5-a", calls=2)
        payload["tokens"] = ["not", "a", "dict"]
        _write_review(self.tmp, "2026-01-01t00", payload)
        html = page_mod.build_page(self.tmp)  # must not raise
        self.assertIn("<th>tokens</th>", html)
        self.assertIn("<td>2</td><td></td>", _row_slice(html, "t5-a"))

    def test_b36b_t6_bool_and_huge_counts_read_zero(self):
        # Red on base: no tokens cell exists on 67c2c33.
        first = _payload("t6-a")
        first["tokens"] = {"in": True, "out": "12"}
        _write_review(self.tmp, "2026-01-01t00", first)
        second = _payload("t6-b")
        second["tokens"] = {"in": float("inf"), "out": "1e999"}
        _write_review(self.tmp, "2026-01-02t00", second)
        html = page_mod.build_page(self.tmp)  # must not raise
        self.assertIn("in 0 / out 12</td>", html)
        self.assertIn("in 0 / out 0</td>", html)

    def test_b36b_t8_nan_inf_true_costs_show_no_cost(self):
        # Red on base: the `in 5 / out 7</td>` cells do not exist on 67c2c33.
        for name, bad_cost in (("t8-a", float("nan")),
                               ("t8-b", "inf"),
                               ("t8-c", True)):
            payload = _payload(name)
            payload["tokens"] = {"in": 5, "out": 7,
                                 "cost_usd": bad_cost}
            _write_review(self.tmp, "2026-01-0%s t00" % name[-1], payload)
        html = page_mod.build_page(self.tmp)
        self.assertEqual(html.count("in 5 / out 7</td>"), 3)
        self.assertNotIn(", $", html)

    def test_b36b_t3_unreadable_row_spans_fourteen_columns(self):
        # Red on base: 67c2c33 writes `colspan="13"`.
        _write_review(self.tmp, "2026-01-01t00", _payload("t3-a"))
        reviews_dir = self.tmp / ".radarhound" / "reviews"
        (reviews_dir / "zzz-bad.json").write_text(
            "{not json", encoding="utf-8")
        html = page_mod.build_page(self.tmp)
        self.assertIn('colspan="14"', html)
        self.assertNotIn('colspan="13"', html)


class TokensTotalsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b36b-totals-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_b36b_t4_totals_sum_only_rows_with_tokens(self):
        # Red on base: that sentence does not exist on 67c2c33.
        first = _payload("t4-a")
        first["tokens"] = {"in": 1000, "out": 200, "cost_usd": 1.00}
        _write_review(self.tmp, "2026-01-01t00", first)
        second = _payload("t4-b")
        second["tokens"] = {"in": 2500, "out": 200, "cost_usd": 0.50}
        _write_review(self.tmp, "2026-01-02t00", second)
        _write_review(self.tmp, "2026-01-03t00", _payload("t4-c"))
        html = page_mod.build_page(self.tmp)
        self.assertIn(
            "Tokens over the rows with usage: in 3,500 / out 400, $1.50.",
            html)

    def test_b36b_t7_totals_without_cost_and_without_tokens(self):
        # Red on base: the `Tokens over the rows with usage:` sentence
        # does not exist on 67c2c33. The no-tokens second check passes on
        # base too; it guards the no-tokens case.
        first = _payload("t7-a")
        first["tokens"] = {"in": 100, "out": 20}
        _write_review(self.tmp, "2026-01-01t00", first)
        second = _payload("t7-b")
        second["tokens"] = {"in": 200, "out": 30}
        _write_review(self.tmp, "2026-01-02t00", second)
        html = page_mod.build_page(self.tmp)
        self.assertIn(
            "Tokens over the rows with usage: in 300 / out 50.", html)
        self.assertNotIn(", $", _totals_sentence(html))
        plain = _workdir("rh-test-b36b-notokens-")
        self.addCleanup(shutil.rmtree, str(plain), True)
        _write_review(plain, "2026-01-01t00", _payload("t7-c"))
        bare = page_mod.build_page(plain)
        self.assertIn("other 0.</p>", bare)
        self.assertNotIn("Tokens over the rows with usage:", bare)


if __name__ == "__main__":
    unittest.main()
