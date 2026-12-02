"""Glob matching: fnmatch on POSIX paths, **/ matches zero directories."""

import unittest

from radarhound.config import match_glob, matches_any


class GlobTest(unittest.TestCase):
    def test_starstar_slash_matches_zero_directories(self):
        self.assertTrue(match_glob("README.md", "**/*.md"))
        self.assertTrue(match_glob("a/b/c.md", "**/*.md"))
        self.assertTrue(match_glob("notes.txt", "**/*.txt"))
        self.assertTrue(match_glob("CHANGELOG.md", "**/CHANGELOG*"))

    def test_starstar_slash_matches_nested(self):
        self.assertTrue(match_glob("app/sync/x.kt", "**/sync/**"))
        self.assertTrue(match_glob("sync/x.kt", "**/sync/**"))
        self.assertTrue(match_glob("a/test/b.py", "**/test/**"))

    def test_non_matches(self):
        self.assertFalse(match_glob("src/Foo.kt", "**/*.md"))
        self.assertFalse(match_glob("src/Foo.kt", "**/sync/**"))
        self.assertFalse(match_glob("README.md", "**/*Test.kt"))

    def test_matches_any(self):
        self.assertTrue(matches_any("a/b.md", ["**/*.kt", "**/*.md"]))
        self.assertFalse(matches_any("a/b.md", ["**/*.kt"]))
        self.assertFalse(matches_any("a/b.md", []))


if __name__ == "__main__":
    unittest.main()
