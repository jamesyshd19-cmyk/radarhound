"""A stray non-UTF-8 byte in a child's output never raises (#53)."""

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

from radarhound import gitutil


def _git(repo, *args):
    subprocess.run(["git"] + list(args), cwd=str(repo), check=True,
                   capture_output=True)


class UndecodableGitOutputTest(unittest.TestCase):
    def test_a_latin1_file_in_a_diff_is_read_with_replacements(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _git(repo, "init", "-q")
            _git(repo, "config", "user.email", "t@example.com")
            _git(repo, "config", "user.name", "t")
            _git(repo, "config", "core.autocrlf", "false")
            (repo / "a.txt").write_bytes(b"one\n")
            _git(repo, "add", "a.txt")
            _git(repo, "commit", "-q", "-m", "one")
            # 0xbc is not valid UTF-8 on its own (Latin-1 for a quarter).
            (repo / "a.txt").write_bytes(b"one\nprice \xbc off\n")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                out = gitutil.run(["diff"], cwd=repo)
            self.assertIn("+price � off", out)
            self.assertNotIn("Traceback", stderr.getvalue())


class EveryTextModeCallReplacesTest(unittest.TestCase):
    def test_each_utf8_subprocess_call_sets_errors(self):
        import re
        root = Path(__file__).resolve().parent.parent / "radarhound"
        missing = []
        for path in root.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"subprocess\.(?:run|Popen)\(", text):
                call = text[match.end():match.end() + 600].split("\n)")[0]
                if 'encoding="utf-8"' in call and "errors=" not in call:
                    line = text.count("\n", 0, match.start()) + 1
                    missing.append("%s:%d" % (path.name, line))
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
