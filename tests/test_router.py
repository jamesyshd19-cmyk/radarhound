"""Router: docs-only skips, small code, high-risk, deep lines, agent docs."""

import dataclasses
import unittest

from radarhound import router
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


def _code(path, lines, status="M"):
    return ChangedFile(path=path, added=lines, deleted=0, status=status)


class RouterTest(unittest.TestCase):
    def test_docs_only_skips_in_both_modes(self):
        files = _scope(ChangedFile(path="README.md", added=8, deleted=2, status="M"))
        docs_mode = router.decide(files, default_config())
        self.assertFalse(docs_mode.review)
        self.assertIn("skipped", docs_mode.reason)
        mode_a = router.decide(
            files, dataclasses.replace(default_config(), router="a")
        )
        self.assertFalse(mode_a.review)
        self.assertIn("skipped", mode_a.reason)

    def test_small_code_reviews_in_docs_mode_skips_in_a(self):
        files = _scope(_code("src/Foo.kt", 20))
        docs_mode = router.decide(files, default_config())
        self.assertTrue(docs_mode.review)
        self.assertEqual(docs_mode.depth, "light")
        mode_a = router.decide(
            files, dataclasses.replace(default_config(), router="a")
        )
        self.assertFalse(mode_a.review)
        self.assertEqual(mode_a.depth, "light")

    def test_high_risk_file_is_deep(self):
        cfg = dataclasses.replace(
            default_config(), router="a", high_risk=["**/sync/**"]
        )
        files = _scope(_code("app/sync/Engine.kt", 5, status="A"))
        decision = router.decide(files, cfg)
        self.assertTrue(decision.review)
        self.assertEqual(decision.depth, "deep")
        self.assertIn("high-risk", decision.reason)

    def test_many_code_lines_are_deep(self):
        cfg = dataclasses.replace(default_config(), router="a")
        big = ChangedFile(path="src/Big.kt", added=300, deleted=101, status="M")
        decision = router.decide(_scope(big), cfg)
        self.assertTrue(decision.review)
        self.assertEqual(decision.depth, "deep")

    def test_agent_docs_flag(self):
        agent = _scope(_code("AGENTS.md", 50))
        skipped = router.decide(agent, default_config())
        self.assertFalse(skipped.review)
        as_code = router.decide(
            agent, dataclasses.replace(default_config(), review_agent_docs=True)
        )
        self.assertTrue(as_code.review)

    def test_reason_is_one_sentence(self):
        decision = router.decide(_scope(_code("src/Foo.kt", 3)), default_config())
        self.assertTrue(decision.reason.strip())
        self.assertNotIn("\n", decision.reason.strip())


if __name__ == "__main__":
    unittest.main()
