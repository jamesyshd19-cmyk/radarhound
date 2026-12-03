"""An ask answer that cannot be read does not count as answered (#28)."""

import io
import json
import os
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from radarhound import engines as engines_mod
from radarhound import review as review_mod
from radarhound.engines.fake import FakeEngine

from tests.test_init_discovery import (
    ASK_JSONL, PROBE_OK, _commit, _git, _make_repo, _pass_entry)


class AskUnparsedTest(unittest.TestCase):
    def _review(self, ask_answer):
        from radarhound.cli import main

        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        old_cwd = Path.cwd()
        os.chdir(repo)
        self.addCleanup(os.chdir, old_cwd)
        _git(repo, "checkout", "-b", "feat")
        _commit(repo, {"a.py": "x = 1\ny = 2\nz = 3\n"})

        def _hunt_respond(task, workdir, tools, model, effort):
            if task.startswith("## Findings under review"):
                return ""
            return PROBE_OK

        opus = FakeEngine(responses={"*": ask_answer})
        hunt = FakeEngine(responses=_hunt_respond)
        engines_mod.register("claude-opus", opus)
        self.addCleanup(engines_mod.unregister, "claude-opus")
        engines_mod.register("fake", hunt)
        self.addCleanup(engines_mod.unregister, "fake")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(main(["init"]), 0)
        (repo / ".radarhound" / "config.toml").write_text(
            'hunt_engines = ["fake"]\nverify_engine = "fake"\n'
            'hunt_mode = "questions"\ntriage_engine = ""\n',
            encoding="utf-8")
        (repo / ".radarhound" / "canary.json").write_text(
            json.dumps({"fake": _pass_entry("fake", hunt),
                        "claude-opus": _pass_entry("claude-opus", opus)}),
            encoding="utf-8")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            info = review_mod.run_review(
                repo=repo, engines={"fake": hunt, "claude-opus": opus})
        payload = json.loads(Path(info["json"]).read_text(encoding="utf-8"))
        asks = [json.loads(line) for line in
                (repo / ".radarhound" / "calls.jsonl").read_text(
                    encoding="utf-8").splitlines()
                if '"stage": "ask"' in line]
        return payload, asks

    def test_unreadable_answer_is_logged_and_not_named(self):
        payload, asks = self._review("I looked at it and it seems fine.")
        self.assertTrue(asks)
        self.assertTrue(all(call.get("parsed") is False for call in asks),
                        asks)
        self.assertEqual(payload["engines"]["ask"], "")

    def test_readable_answer_is_named(self):
        payload, asks = self._review(ASK_JSONL)
        self.assertTrue(all(call.get("parsed") is True for call in asks),
                        asks)
        self.assertEqual(payload["engines"]["ask"], "claude-opus")


if __name__ == "__main__":
    unittest.main()
