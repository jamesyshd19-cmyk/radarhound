"""#125: long commands load all of radarhound before they start."""

import io
import os
import subprocess
import sys
import unittest
import unittest.mock as mock
from contextlib import redirect_stderr
from pathlib import Path

from radarhound import cli
from radarhound import review as review_mod

ROOT = Path(__file__).resolve().parent.parent


class PreloadTest(unittest.TestCase):
    def test_every_module_is_imported_in_a_fresh_process(self):
        # In this process other tests import them already; a fresh one
        # proves the loop does the work.
        code = ("import sys; from radarhound import review; "
                "assert 'radarhound.page' not in sys.modules; "
                "review._preload_modules(); "
                "print(all(n in sys.modules for n in ("
                "'radarhound.page', 'radarhound.feedback', "
                "'radarhound.passes.verify', 'radarhound.engines.template')))")
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        proc = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                              env=env, capture_output=True, text=True)
        self.assertEqual(proc.stdout.strip(), "True", proc.stderr)

    def test_a_long_command_preloads_before_it_runs(self):
        calls = []
        with mock.patch.object(review_mod, "_preload_modules",
                               side_effect=lambda: calls.append("preload")):
            with mock.patch.object(cli, "_main",
                                   side_effect=lambda argv: calls.append(
                                       argv[0]) or 0):
                cli.main(["review", "--base", "main"])
                cli.main(["config", "show"])
                cli.main(["--memory-dir", "m", "learn", "--distill"])
        self.assertEqual(calls, ["preload", "review", "config",
                                 "preload", "--memory-dir"])

    def test_an_import_error_in_any_long_command_says_run_it_again(self):
        for argv in (["review", "--base", "main"], ["learn", "--distill"],
                     ["eval", "k.json"]):
            err = io.StringIO()
            with mock.patch.object(
                    cli, "_main",
                    side_effect=ImportError("cannot import name 'feedback'")):
                with redirect_stderr(err):
                    code = cli.main(argv)
            self.assertEqual(code, 2)
            self.assertIn("probably upgraded or reinstalled while `rh %s` "
                          "ran. Run it again." % argv[0], err.getvalue())

    def test_a_missing_package_file_says_run_it_again(self):
        package = Path(cli.__file__).resolve().parent
        missing = FileNotFoundError(2, "No such file",
                                    str(package / "resources" / "x.md"))
        err = io.StringIO()
        with mock.patch.object(cli, "_main", side_effect=missing):
            with redirect_stderr(err):
                self.assertEqual(cli.main(["review"]), 2)
        self.assertIn("Run it again.", err.getvalue())
        other = FileNotFoundError(2, "No such file", "/elsewhere/x")
        with mock.patch.object(cli, "_main", side_effect=other):
            with self.assertRaises(FileNotFoundError):
                cli.main(["review"])


if __name__ == "__main__":
    unittest.main()
