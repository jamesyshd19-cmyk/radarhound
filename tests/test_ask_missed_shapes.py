"""B14: the hunt asks about the shapes another reviewer caught and we missed."""

import unittest

from radarhound.passes import hunt as hunt_mod
from radarhound.passes import questions as qmod
from radarhound.scope import ChangedFile


KEY_PHRASES = (
    "root can be a list",
    "weaker match",
    "incompleteness",
    "only logged",
    "skips a lock",
    "deleted / tombstone",
    "one snapshot",
)


def _also_sentence(prefix):
    start = prefix.index("Also check:")
    end = prefix.index("\n", start)
    return prefix[start:end].strip()


class AskPrefixB14Test(unittest.TestCase):
    def test_prefix_has_also_check_and_seven_phrases(self):
        prefix = qmod.load_ask_prefix()
        self.assertIn("Also check:", prefix)
        for phrase in KEY_PHRASES:
            self.assertIn(phrase, prefix)
        # Order matches the brief.
        positions = [prefix.index(phrase) for phrase in KEY_PHRASES]
        self.assertEqual(positions, sorted(positions))

    def test_also_check_is_one_semicolon_sentence(self):
        prefix = qmod.load_ask_prefix()
        sentence = _also_sentence(prefix)
        self.assertTrue(sentence.endswith("."))
        # Fourteen items separated by semicolons (seven from B14, four from B15, one from B19, one from B23, one from B27).
        self.assertEqual(sentence.count(";"), 13)
        # One sentence: only the final full stop.
        self.assertEqual(sentence.count("."), 1)

    def test_also_check_stays_project_neutral(self):
        prefix = qmod.load_ask_prefix()
        sentence = _also_sentence(prefix)
        self.assertNotIn("stock", sentence)
        self.assertNotIn(".kt", sentence)
        self.assertNotIn("stock", prefix)
        self.assertNotIn(".kt", prefix)

    def test_built_ask_task_contains_also_check(self):
        scope_files = [ChangedFile(path="a.py", added=2, deleted=0,
                                   status="M")]
        task = qmod.build_ask_task(["a.py"], "diff text", scope_files,
                                   per_chunk=6)
        self.assertIn("Also check:", task)


class CodeLensesB14Test(unittest.TestCase):
    def test_lenses_have_eighth_lens(self):
        lenses = hunt_mod.load_code_lenses()
        self.assertIn("Look through all eight lenses:", lenses)
        self.assertIn("contracts and siblings", lenses)

    def test_sweep_task_contains_contracts_and_siblings(self):
        scope_files = [ChangedFile(path="a.py", added=2, deleted=0,
                                   status="M")]
        task = hunt_mod.build_task(["a.py"], "diff text", scope_files)
        self.assertIn("contracts and siblings", task)


class OutputContractB14Test(unittest.TestCase):
    def test_contract_names_eight_lenses(self):
        self.assertIn("one of the eight lenses", hunt_mod.OUTPUT_CONTRACT)
        self.assertNotIn("one of the seven lenses", hunt_mod.OUTPUT_CONTRACT)


if __name__ == "__main__":
    unittest.main()
