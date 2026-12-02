"""B21: a test declared as a pin of unchanged behaviour is not a defect for passing on base."""

import unittest

from radarhound.passes import hunt as hunt_mod
from radarhound.passes import verify as verify_mod


class VerdictPinTest(unittest.TestCase):
    def test_instruction_names_pin_as_refuted(self):
        text = verify_mod.VERDICT_INSTRUCTION
        self.assertIn("declares a pin of unchanged behaviour", text)
        self.assertIn("is REFUTED (cite the comment)", text)

    def test_instruction_still_ends_with_refuted_tail(self):
        text = verify_mod.VERDICT_INSTRUCTION
        self.assertTrue(
            text.endswith("REFUTED lines need none of these."))


class LensesPinTest(unittest.TestCase):
    def test_tests_lens_has_pin_exception(self):
        lenses = hunt_mod.load_code_lenses()
        lines = [line for line in lenses.splitlines()
                 if line.startswith("tests tell the truth:")]
        self.assertEqual(len(lines), 1)
        self.assertIn("green on base on purpose", lines[0])


if __name__ == "__main__":
    unittest.main()
