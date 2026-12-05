"""#115: `rh review !N` and `#N` are the forms GitLab and GitHub print."""

import unittest

from radarhound import cli


class ShorthandTest(unittest.TestCase):
    def test_mr_and_pr_forms(self):
        self.assertEqual(cli._shorthand_refs(["review", "!439"]),
                         ["review", "--mr", "439"])
        self.assertEqual(cli._shorthand_refs(["review", "#12", "--post"]),
                         ["review", "--pr", "12", "--post"])
        self.assertEqual(cli._shorthand_refs(["review", "PR#7"]),
                         ["review", "--pr", "7"])

    def test_values_and_other_commands_are_left_alone(self):
        self.assertEqual(
            cli._shorthand_refs(["review", "--title", "#5", "!6"]),
            ["review", "--title", "#5", "--mr", "6"])
        self.assertEqual(cli._shorthand_refs(["feedback", "!4"]),
                         ["feedback", "!4"])
        self.assertEqual(cli._shorthand_refs(["review", "!x"]),
                         ["review", "!x"])

    def test_the_parser_takes_the_rewritten_form(self):
        args = cli.build_parser().parse_args(
            cli._shorthand_refs(["review", "!439", "--scope", "latest"]))
        self.assertEqual(args.mr, "439")
        self.assertEqual(args.scope, "latest")


if __name__ == "__main__":
    unittest.main()
