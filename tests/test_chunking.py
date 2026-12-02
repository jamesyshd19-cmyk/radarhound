"""Chunking: file+test grouping, limits, oversize files, docs exclusion."""

import dataclasses
import unittest

from radarhound import chunking
from radarhound.config import default_config
from radarhound.scope import ChangedFile, Scope


def _scope(*files):
    return Scope(
        base_sha="b" * 40,
        head_sha="h" * 40,
        range_from="b" * 40,
        files=list(files),
        incremental=False,
    )


def _text(lines):
    return "x\n" * lines


class ChunkingTest(unittest.TestCase):
    def test_file_and_test_kept_together(self):
        cfg = dataclasses.replace(default_config(), chunk_diff_lines=1200)
        files = _scope(
            ChangedFile(path="src/Foo.kt", added=50, deleted=0, status="M"),
            ChangedFile(path="src/FooTest.kt", added=50, deleted=0, status="M"),
        )
        diffs = {"src/Foo.kt": _text(50), "src/FooTest.kt": _text(50)}
        chunks = chunking.make_chunks(files, diffs, cfg)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(set(chunks[0].files), {"src/Foo.kt", "src/FooTest.kt"})
        self.assertEqual(chunks[0].diff_lines, 100)

    def test_test_prefix_form_kept_together(self):
        cfg = dataclasses.replace(default_config(), chunk_diff_lines=1200)
        files = _scope(
            ChangedFile(path="lib/foo.py", added=10, deleted=0, status="M"),
            ChangedFile(path="lib/test_foo.py", added=10, deleted=0, status="M"),
        )
        diffs = {"lib/foo.py": _text(10), "lib/test_foo.py": _text(10)}
        chunks = chunking.make_chunks(files, diffs, cfg)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(set(chunks[0].files), {"lib/foo.py", "lib/test_foo.py"})

    def test_limit_respected(self):
        cfg = dataclasses.replace(default_config(), chunk_diff_lines=1200)
        files = _scope(
            ChangedFile(path="a/one.py", added=800, deleted=0, status="M"),
            ChangedFile(path="b/two.py", added=800, deleted=0, status="M"),
            ChangedFile(path="c/three.py", added=800, deleted=0, status="M"),
        )
        diffs = {
            "a/one.py": _text(800),
            "b/two.py": _text(800),
            "c/three.py": _text(800),
        }
        chunks = chunking.make_chunks(files, diffs, cfg)
        self.assertEqual(len(chunks), 3)
        for chunk in chunks:
            self.assertLessEqual(chunk.diff_lines, 1200)

    def test_oversize_file_gets_own_chunk(self):
        cfg = dataclasses.replace(default_config(), chunk_diff_lines=1200)
        files = _scope(
            ChangedFile(path="src/Huge.kt", added=2000, deleted=0, status="A"),
        )
        chunks = chunking.make_chunks(files, {"src/Huge.kt": _text(2000)}, cfg)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].files, ["src/Huge.kt"])
        self.assertEqual(chunks[0].diff_lines, 2000)

    def test_docs_excluded(self):
        cfg = dataclasses.replace(default_config(), chunk_diff_lines=1200)
        files = _scope(
            ChangedFile(path="README.md", added=10, deleted=0, status="M"),
            ChangedFile(path="src/Foo.kt", added=10, deleted=0, status="M"),
        )
        diffs = {"README.md": _text(10), "src/Foo.kt": _text(10)}
        chunks = chunking.make_chunks(files, diffs, cfg)
        seen = [path for chunk in chunks for path in chunk.files]
        self.assertEqual(seen, ["src/Foo.kt"])


if __name__ == "__main__":
    unittest.main()
