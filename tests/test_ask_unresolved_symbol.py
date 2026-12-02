"""B27: ask whether new code names a symbol that will not resolve."""

import unittest

from radarhound.passes import hunt as hunt_mod
from radarhound.passes import questions as qmod
from radarhound.scope import ChangedFile

PREFIX_PHRASE = "a factory function used as a type"
PREFIX_ANCHOR = "although a sibling close path waits"
LENSES_PHRASE = "a test that will not compile"


class AskPrefixB27Test(unittest.TestCase):
    def test_prefix_holds_unresolved_symbol_after_sibling_close(self):
        prefix = qmod.load_ask_prefix()
        self.assertIn(PREFIX_PHRASE, prefix)
        self.assertIn(PREFIX_ANCHOR, prefix)
        self.assertGreater(
            prefix.index(PREFIX_PHRASE),
            prefix.index(PREFIX_ANCHOR),
        )

    def test_built_ask_task_contains_unresolved_symbol(self):
        scope_files = [ChangedFile(path="a.py", added=2, deleted=0,
                                   status="M")]
        task = qmod.build_ask_task(["a.py"], "diff text", scope_files,
                                   per_chunk=6)
        self.assertIn(PREFIX_PHRASE, task)


class LensesB27Test(unittest.TestCase):
    def test_lenses_hold_uncompilable_test(self):
        lenses = hunt_mod.load_code_lenses()
        lines = [line for line in lenses.splitlines()
                 if line.startswith("tests tell the truth:")]
        self.assertEqual(len(lines), 1)
        self.assertIn(LENSES_PHRASE, lines[0])


if __name__ == "__main__":
    unittest.main()
