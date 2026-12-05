"""#122: a new clone's first review names every engine that needs a canary."""

import dataclasses
import io
import unittest
from contextlib import redirect_stderr

from radarhound import review as review_mod
from radarhound.config import default_config

_PASS = {"find": True, "write_blocked": True, "shell_blocked": True}


class FirstCanaryTest(unittest.TestCase):
    def _cfg(self):
        return dataclasses.replace(
            default_config(), hunt_engines=["claude"], verify_engine="claude",
            ask_engine="claude-opus", triage_engine="claude-opus",
            classifier_engine="claude", distill_engine="claude")

    def test_no_canary_at_all_names_one_command_for_every_engine(self):
        err = io.StringIO()
        with redirect_stderr(err):
            with self.assertRaises(SystemExit) as raised:
                review_mod._pick_hunt_engine(self._cfg(), {}, None)
        self.assertEqual(raised.exception.code, 3)
        self.assertIn("(tried: claude); run `rh canary claude claude-opus` "
                      "first", err.getvalue())

    def test_engines_that_passed_are_left_out(self):
        self.assertEqual(
            review_mod._engines_without_canary(
                self._cfg(), {"claude": dict(_PASS)}),
            ["claude-opus"])
        self.assertEqual(
            review_mod._engines_without_canary(
                self._cfg(), {"claude": dict(_PASS),
                              "claude-opus": dict(_PASS)}),
            [])


if __name__ == "__main__":
    unittest.main()
