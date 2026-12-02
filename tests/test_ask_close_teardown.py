"""B23: ask whether a message queued just before a close event is torn down by the close."""

import unittest

from radarhound.passes import hunt as hunt_mod
from radarhound.passes import questions as qmod
from radarhound.scope import ChangedFile

PREFIX_PHRASE = (
    "queued on a path that then emits the screen's close or dismiss event"
)
LENSES_PHRASE = "message queued just before a close event"


class AskPrefixB23Test(unittest.TestCase):
    def test_prefix_holds_close_teardown_after_fail_open(self):
        prefix = qmod.load_ask_prefix()
        self.assertIn(PREFIX_PHRASE, prefix)
        self.assertIn("(fail-open)", prefix)
        self.assertGreater(
            prefix.index(PREFIX_PHRASE),
            prefix.index("(fail-open)"),
        )

    def test_built_ask_task_contains_close_teardown(self):
        scope_files = [ChangedFile(path="a.py", added=2, deleted=0,
                                   status="M")]
        task = qmod.build_ask_task(["a.py"], "diff text", scope_files,
                                   per_chunk=6)
        self.assertIn(PREFIX_PHRASE, task)


class LensesB23Test(unittest.TestCase):
    def test_lenses_hold_close_teardown(self):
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
