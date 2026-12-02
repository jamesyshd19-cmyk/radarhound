"""Config B3: classifier/router-b/stats keys, defaults, types (B3)."""

import io
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from radarhound import config


def _git(repo, *args):
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), proc.stderr))
    return proc.stdout


def _make_repo():
    repo = Path(tempfile.mkdtemp(prefix="rh-test-configb3-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    return repo


def _write_config(repo, text):
    confdir = repo / ".radarhound"
    confdir.mkdir(parents=True, exist_ok=True)
    (confdir / "config.toml").write_text(text, encoding="utf-8")


class ConfigB3Test(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(self.repo), True)

    def test_b3_defaults(self):
        cfg = config.load(self.repo)
        self.assertEqual(cfg.classifier_engine, "claude")
        self.assertEqual(cfg.classifier_effort, "low")
        self.assertEqual(cfg.repo_description, "")
        self.assertEqual(cfg.review_round_minutes, 15)
        self.assertEqual(cfg.paid_reviewer_monthly_usd, 60)
        self.assertEqual(cfg.paid_reviewer_target_usd, 30)
        self.assertAlmostEqual(cfg.replace_gate, 0.80)
        self.assertEqual(
            cfg.subscription_engines, ["muse", "opencode", "claude", "claude-opus", "agy"])

    def test_b3_override_from_toml(self):
        _write_config(
            self.repo,
            'classifier_engine = "muse"\nclassifier_effort = "high"\n'
            'repo_description = "items"\nreview_round_minutes = 20\n'
            'paid_reviewer_monthly_usd = 100\npaid_reviewer_target_usd = 50\n'
            'replace_gate = 0.9\n'
            'subscription_engines = ["muse"]\nrouter = "b"\n',
        )
        cfg = config.load(self.repo)
        self.assertEqual(cfg.classifier_engine, "muse")
        self.assertEqual(cfg.classifier_effort, "high")
        self.assertEqual(cfg.repo_description, "items")
        self.assertEqual(cfg.review_round_minutes, 20)
        self.assertEqual(cfg.paid_reviewer_monthly_usd, 100)
        self.assertEqual(cfg.paid_reviewer_target_usd, 50)
        self.assertAlmostEqual(cfg.replace_gate, 0.9)
        self.assertEqual(cfg.subscription_engines, ["muse"])
        self.assertEqual(cfg.router, "b")

    def test_b3_wrong_types_exit_2(self):
        for text, key in (
            ("classifier_engine = 5\n", "classifier_engine"),
            ("review_round_minutes = \"many\"\n", "review_round_minutes"),
            ("paid_reviewer_monthly_usd = \"x\"\n", "paid_reviewer_monthly_usd"),
            ("replace_gate = \"high\"\n", "replace_gate"),
            ("subscription_engines = \"x\"\n", "subscription_engines"),
            ("repo_description = 5\n", "repo_description"),
        ):
            _write_config(self.repo, text)
            err = io.StringIO()
            with redirect_stderr(err):
                with self.assertRaises(SystemExit) as raised:
                    config.load(self.repo)
            self.assertEqual(raised.exception.code, 2)
            self.assertIn(key, err.getvalue())

    def test_default_toml_has_b3_keys_with_comments(self):
        text = config.DEFAULT_TOML
        data = tomllib.loads(text)
        for key in ("classifier_engine", "classifier_effort",
                    "repo_description", "review_round_minutes",
                    "paid_reviewer_monthly_usd", "paid_reviewer_target_usd",
                    "replace_gate", "subscription_engines"):
            self.assertIn(key, data)
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("["):
                continue
            name = stripped.split("=")[0].strip()
            if name in ("classifier_engine", "classifier_effort",
                        "repo_description", "review_round_minutes",
                        "paid_reviewer_monthly_usd",
                        "paid_reviewer_target_usd", "replace_gate",
                        "subscription_engines"):
                self.assertIn("#", stripped, name)


if __name__ == "__main__":
    unittest.main()
