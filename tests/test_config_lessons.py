"""Config B2: lesson/learn keys, defaults, overrides, types (B2)."""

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
    repo = Path(tempfile.mkdtemp(prefix="rh-test-configb2-")).resolve()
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


class ConfigB2Test(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(self.repo), True)

    def test_b2_defaults(self):
        cfg = config.load(self.repo)
        self.assertEqual(cfg.lessons_max_per_chunk, 30)
        self.assertEqual(cfg.lessons_max_chars, 6000)
        self.assertEqual(cfg.distill_engine, "claude")
        self.assertEqual(cfg.distill_every, 5)
        self.assertEqual(cfg.distill_batch, 40)
        self.assertEqual(cfg.gitlab_project, "")
        self.assertEqual(
            cfg.review_bot_users, [])
        self.assertEqual(cfg.repo_label, "app")

    def test_b2_override_from_toml(self):
        _write_config(
            self.repo,
            'distill_every = 3\ndistill_batch = 10\n'
            'gitlab_project = "acme/shop-app"\n'
            'repo_label = "local"\n'
            'review_bot_users = ["someone"]\n'
            'lessons_max_per_chunk = 12\nlessons_max_chars = 1000\n'
            'distill_engine = "muse"\n',
        )
        cfg = config.load(self.repo)
        self.assertEqual(cfg.distill_every, 3)
        self.assertEqual(cfg.distill_batch, 10)
        self.assertEqual(cfg.gitlab_project, "acme/shop-app")
        self.assertEqual(cfg.repo_label, "local")
        self.assertEqual(cfg.review_bot_users, ["someone"])
        self.assertEqual(cfg.lessons_max_per_chunk, 12)
        self.assertEqual(cfg.lessons_max_chars, 1000)
        self.assertEqual(cfg.distill_engine, "muse")

    def test_b2_wrong_types_exit_2(self):
        for text, key in (
            ("distill_every = \"many\"\n", "distill_every"),
            ("gitlab_project = 5\n", "gitlab_project"),
            ("review_bot_users = \"x\"\n", "review_bot_users"),
            ("lessons_max_per_chunk = \"lots\"\n", "lessons_max_per_chunk"),
        ):
            _write_config(self.repo, text)
            err = io.StringIO()
            with redirect_stderr(err):
                with self.assertRaises(SystemExit) as raised:
                    config.load(self.repo)
            self.assertEqual(raised.exception.code, 2)
            self.assertIn(key, err.getvalue())

    def test_default_toml_has_b2_keys_with_comments(self):
        text = config.DEFAULT_TOML
        data = tomllib.loads(text)
        for key in ("lessons_max_per_chunk", "lessons_max_chars",
                    "distill_engine", "distill_every", "distill_batch",
                    "gitlab_project", "review_bot_users", "repo_label"):
            self.assertIn(key, data)
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("["):
                continue
            name = stripped.split("=")[0].strip()
            if name in ("lessons_max_per_chunk", "lessons_max_chars",
                        "distill_engine", "distill_every", "distill_batch",
                        "gitlab_project", "review_bot_users", "repo_label"):
                self.assertIn("#", stripped, name)


if __name__ == "__main__":
    unittest.main()
