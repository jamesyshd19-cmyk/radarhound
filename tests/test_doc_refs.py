"""Paths cited in changed docs that do not exist at head (#148)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from radarhound import docrefs as docrefs_mod
from radarhound import output as output_mod
from radarhound import router as router_mod
from radarhound.config import default_config


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=str(repo), check=True,
                          capture_output=True, text=True).stdout


class CitedPathsTest(unittest.TestCase):
    def test_paths_with_a_folder_and_an_extension(self):
        text = ("See `src/app/main.py:12`, tools/run.sh and docs/a.md. "
                "Not https://host/x/y.py, /usr/lib/z.so, and/or, 1/2, "
                "src/*.py or {src}/x.py.")
        self.assertEqual(docrefs_mod.cited_paths(text),
                         ["src/app/main.py", "tools/run.sh", "docs/a.md"])

    def test_missing_refs_resolve_from_root_and_doc_folder(self):
        files = {"src/a.py", "docs/guide/b.md"}
        folders = {"src", "docs", "docs/guide"}
        added = {"docs/guide/index.md": {
            3: "uses src/a.py and ../guide/b.md",
            4: "and ./b.md, src/gone.py",
            9: "old/thing.txt",
        }}
        self.assertEqual(
            docrefs_mod.missing_refs(added, files, folders),
            [{"doc": "docs/guide/index.md", "line": 4, "ref": "src/gone.py"},
             {"doc": "docs/guide/index.md", "line": 9,
              "ref": "old/thing.txt"}])

    def test_the_list_is_capped(self):
        added = {"a.md": {n: "x/%d.py" % n for n in range(1, 80)}}
        self.assertEqual(len(docrefs_mod.missing_refs(added, set(), set())),
                         docrefs_mod.MAX_PER_REVIEW)


class FindInRepoTest(unittest.TestCase):
    def test_only_added_lines_and_only_missing_paths(self):
        repo = Path(tempfile.mkdtemp(prefix="rh-test-docrefs-"))
        self.addCleanup(shutil.rmtree, str(repo), True)
        _git(repo, "init", "-q")
        _git(repo, "config", "user.email", "t@example.com")
        _git(repo, "config", "user.name", "t")
        (repo / "src").mkdir()
        (repo / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "LIST.md").write_text("old/gone.py\n", encoding="utf-8")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "base")
        base = _git(repo, "rev-parse", "HEAD").strip()
        with open(repo / "LIST.md", "a", encoding="utf-8") as handle:
            handle.write("- src/a.py: kept\n- src/b.py: removed\n")
        _git(repo, "commit", "-qam", "head")
        head = _git(repo, "rev-parse", "HEAD").strip()
        diff = _git(repo, "diff", "%s..%s" % (base, head), "--", "LIST.md")
        found = docrefs_mod.find(repo, head, ["LIST.md"], {"LIST.md": diff})
        self.assertEqual(found, [{"doc": "LIST.md", "line": 3,
                                  "ref": "src/b.py"}])

    def test_a_git_failure_returns_nothing(self):
        self.assertEqual(docrefs_mod.find(
            "/nonexistent-rh", "h", ["a.md"], {"a.md": "@@ -0,0 +1 @@\n+x/y.py\n"}),
            [])


def _scope(files):
    return SimpleNamespace(
        files=[SimpleNamespace(path=p, added=a, deleted=0, status="modified",
                               old_path="") for p, a in files],
        head_sha="h" * 40, base_sha="b" * 40, range_from="b" * 40,
        incremental=False)


class ReasonAndReportTest(unittest.TestCase):
    def test_the_reason_names_prose_documents_not_reviewed(self):
        scope = _scope([("app.py", 5), ("tools/LIST.md", 800),
                        ("notes.md", 3)])
        decision = router_mod.decide(scope, default_config(), {})
        self.assertTrue(decision.review)
        self.assertIn("; not reviewed: 2 prose documents (notes.md, "
                      "tools/LIST.md)", decision.reason)

    def test_the_report_lists_missing_cited_paths(self):
        scope = _scope([("a.md", 2)])
        decision = SimpleNamespace(review=True, depth="light", reason="r")
        payload = output_mod.build_payload(
            "rid1", scope, decision, [], [], [], [], [], [], None,
            {"hunt": "?", "verify": "?"}, 1.0)
        payload["doc_missing_refs"] = [
            {"doc": "a.md", "line": 2, "ref": "src/gone.py"}]
        md = output_mod.render_markdown(payload, [], scope)
        self.assertIn("## Paths cited in changed docs that do not exist", md)
        self.assertIn("- a.md:2 cites `src/gone.py`", md)
        del payload["doc_missing_refs"]
        self.assertNotIn("Paths cited in changed docs",
                         output_mod.render_markdown(payload, [], scope))


if __name__ == "__main__":
    unittest.main()
