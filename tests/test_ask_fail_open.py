"""B19: ask about a failure branch that skips the success path's gate."""

import unittest

from radarhound.passes import hunt as hunt_mod
from radarhound.passes import questions as qmod
from radarhound.scope import ChangedFile

PREFIX_PHRASE = (
    "without the check the success path applies first (fail-open)"
)
LENSES_PHRASE = (
    "failure branch acting without the success path's check (fail-open)"
)


class AskPrefixB19Test(unittest.TestCase):
    def test_prefix_holds_fail_open_after_moment(self):
        prefix = qmod.load_ask_prefix()
        self.assertIn(PREFIX_PHRASE, prefix)
        self.assertIn("different source or moment", prefix)
        self.assertGreater(
            prefix.index(PREFIX_PHRASE),
            prefix.index("different source or moment"),
        )

    def test_built_ask_task_contains_fail_open(self):
        scope_files = [ChangedFile(path="a.py", added=2, deleted=0,
                                   status="M")]
        task = qmod.build_ask_task(["a.py"], "diff text", scope_files,
                                   per_chunk=6)
        self.assertIn(PREFIX_PHRASE, task)


class LensesB19Test(unittest.TestCase):
    def test_lenses_hold_fail_open(self):
        lenses = hunt_mod.load_code_lenses()
        self.assertIn(LENSES_PHRASE, lenses)

    def test_lenses_phrase_on_contracts_line(self):
        lenses = hunt_mod.load_code_lenses()
        lines = lenses.splitlines()
        contracts = [line for line in lines
                     if line.startswith("contracts and siblings:")]
        self.assertEqual(len(contracts), 1)
        self.assertIn(LENSES_PHRASE, contracts[0])


if __name__ == "__main__":
    unittest.main()
