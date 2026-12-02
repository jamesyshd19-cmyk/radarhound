"""B9b3b: generic default domains plus project domains, capped scan lists."""

import dataclasses
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from radarhound import discover as discover_mod
from radarhound import project as project_mod
from radarhound import router as router_mod
from radarhound.config import default_config
from radarhound.engines.fake import FakeEngine
from radarhound.scope import ChangedFile, Scope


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
    repo = Path(tempfile.mkdtemp(prefix="rh-test-b9b3b-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    return repo


def _write_canary(repo, name="opencode"):
    base = Path(repo) / ".radarhound"
    base.mkdir(parents=True, exist_ok=True)
    try:
        existing = json.loads((base / "canary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        existing = {}
    from radarhound import canary as _canary_mod

    existing[name] = {"engine": name, "find": True,
                      "write_blocked": True, "shell_blocked": True,
                      "effort_names": [], "seconds": 0.1,
                      "help_excerpt": "",
                      "ts": "2026-01-01T00:00:00+00:00",
                      "cmd_hash": _canary_mod.engine_cmd_hash(FakeEngine())}
    (base / "canary.json").write_text(json.dumps(existing), encoding="utf-8")


def _small_scope(repo):
    head = _git(repo, "rev-parse", "HEAD").strip()
    base = _git(repo, "merge-base", "main", "HEAD").strip()
    return Scope(
        base_sha=base, head_sha=head, range_from=base,
        files=[ChangedFile(path="src.py", added=1, deleted=1,
                            status="M")],
        incremental=False,
    )


def _commit_many_features(repo, count=205):
    target = repo / "features"
    target.mkdir(parents=True, exist_ok=True)
    for index in range(count):
        (target / ("f%03d.feature" % index)).write_text(
            "feature %d\n" % index, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "add features")


class DefaultDomainsB9b3bTest(unittest.TestCase):
    def test_classifier_keys_are_generic_six(self):
        self.assertEqual(
            router_mod.CLASSIFIER_KEYS,
            ("money", "auth", "schema", "sync", "concurrency", "security"))

    def test_task_uses_default_domains(self):
        task = router_mod.build_classifier_task("S")
        self.assertNotIn("stock", task)
        self.assertNotIn("ui_data", task)
        self.assertIn(
            "- security: Does this change handle untrusted input", task)
        self.assertIn('Example answer: {"money": 0.0, ', task)
        self.assertNotIn("{domain_lines}", task)
        self.assertNotIn("{example}", task)


class ParseDomainItemB9b3bTest(unittest.TestCase):
    def test_valid_item(self):
        self.assertEqual(
            router_mod.parse_domain_item(
                "Inventory: Does this change touch stock levels?"),
            ("inventory", "Does this change touch stock levels?"))

    def test_invalid_items(self):
        self.assertIsNone(router_mod.parse_domain_item("no colon"))
        self.assertIsNone(router_mod.parse_domain_item("9bad: q"))
        self.assertIsNone(router_mod.parse_domain_item("k: "))
        self.assertIsNone(router_mod.parse_domain_item("k: a\tb"))
        self.assertIsNone(router_mod.parse_domain_item("k: " + "x" * 201))


class ClassifierDomainsB9b3bTest(unittest.TestCase):
    def test_replace_append_and_bad_item(self):
        cfg = dataclasses.replace(
            default_config(),
            router_b_domains=["inventory: Q1?", "money: Q2?", "bad item"])
        domains, problems = router_mod.classifier_domains(cfg)
        self.assertEqual(
            [key for key, _q in domains],
            ["money", "auth", "schema", "sync", "concurrency",
             "security", "inventory"])
        self.assertEqual(domains[0], ("money", "Q2?"))
        self.assertEqual(len(problems), 1)
        self.assertIn("'bad item'", problems[0])

    def test_new_keys_capped_at_twelve(self):
        cfg = dataclasses.replace(
            default_config(),
            router_b_domains=["d%d: Q?" % index for index in range(1, 8)])
        domains, problems = router_mod.classifier_domains(cfg)
        self.assertEqual(len(domains), 12)
        self.assertEqual(len(problems), 1)
        self.assertIn("12 domains at most", problems[0])
        self.assertIn("d7", problems[0])


class ParseAnswerWithDomainsB9b3bTest(unittest.TestCase):
    def test_extra_domain_parsed_and_promoted(self):
        keys = ["money", "auth", "schema", "sync", "concurrency",
                "security", "inventory"]
        full = {key: 0.0 for key in
                ["money", "auth", "schema", "sync", "concurrency",
                 "security"]}
        full["inventory"] = 0.8
        probs = router_mod.parse_classifier_answer(
            json.dumps(full), keys=keys)
        self.assertIsNotNone(probs)
        self.assertEqual(len(probs), 7)
        self.assertEqual(probs["inventory"], 0.8)
        missing = {key: 0.0 for key in
                   ["money", "auth", "schema", "sync", "concurrency",
                    "security"]}
        self.assertIsNone(
            router_mod.parse_classifier_answer(json.dumps(missing),
                                               keys=keys))
        only_inventory = {key: 0.0 for key in keys}
        only_inventory["inventory"] = 0.9
        self.assertEqual(
            router_mod.promoted_keys(only_inventory, keys), ["inventory"])


class RouterBConfiguredDomainB9b3bTest(unittest.TestCase):
    def setUp(self):
        self.repo = _make_repo()
        (self.repo / "src.py").write_text("print(1)\n", encoding="utf-8")
        _git(self.repo, "add", "src.py")
        _git(self.repo, "commit", "-m", "base subject")
        _git(self.repo, "checkout", "-b", "feat")
        (self.repo / "src.py").write_text("print(2)\n", encoding="utf-8")
        _git(self.repo, "add", "src.py")
        _git(self.repo, "commit", "-m", "small tweak")
        self.addCleanup(shutil.rmtree, str(self.repo), True)
        _write_canary(self.repo, "opencode")

    def test_configured_domain_promotes(self):
        from radarhound import review as review_mod

        cfg = dataclasses.replace(
            default_config(), router="b", classifier_engine="opencode",
            router_b_domains=["inventory: Does this change touch stock levels?"])
        answer = {key: 0.0 for key in
                  ["money", "auth", "schema", "sync", "concurrency",
                   "security"]}
        answer["inventory"] = 0.9
        engine = FakeEngine(responses={"*": json.dumps(answer)})
        decision, used = review_mod._run_router_b_classifier(
            self.repo, _small_scope(self.repo), cfg, {"opencode": engine})
        self.assertTrue(used)
        self.assertTrue(decision.review)
        self.assertIn("router b promotes (inventory)", decision.reason)
        self.assertIn(
            "- inventory: Does this change touch stock levels?",
            engine.calls[0]["task"])


class ProfileDomainsB9b3bTest(unittest.TestCase):
    def test_profile_suggests_domains_and_overrides(self):
        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        cfg = default_config()
        answer = "\n".join([
            "Shop app.",
            "",
            "```json",
            json.dumps({"high_risk": [], "spec_globs": [],
                        "domains": ["inventory: Q?", "bad"]}),
            "```",
        ])
        engine = FakeEngine(responses={"*": answer})
        text, suggestions, error = discover_mod.profile(
            repo, {"stack": []}, cfg, engine)
        self.assertEqual(error, "")
        self.assertIn("domains", suggestions)
        overrides, from_profile_keys = project_mod._discover_overrides(
            {"stack": []}, suggestions, default_config())
        self.assertEqual(overrides["router_b_domains"], ["inventory: Q?"])
        self.assertIn("router_b_domains", from_profile_keys)


class ConfigDomainsB9b3bTest(unittest.TestCase):
    def test_default_empty_and_toml_loads(self):
        self.assertEqual(default_config().router_b_domains, [])
        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        rh_dir = repo / ".radarhound"
        rh_dir.mkdir(parents=True, exist_ok=True)
        (rh_dir / "config.toml").write_text(
            'router_b_domains = ["a: b?"]\n', encoding="utf-8")
        from radarhound import config as config_mod

        cfg = config_mod.load(repo)
        self.assertEqual(cfg.router_b_domains, ["a: b?"])


class ScanCapB9b3bTest(unittest.TestCase):
    def test_large_repo_capped_and_small_repo_empty(self):
        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        _commit_many_features(repo, 205)
        result = discover_mod.scan(repo)
        self.assertEqual(len(result["spec_files"]), 200)
        self.assertEqual(result["truncated"], {"spec_files": 205})
        stored = json.loads(
            (repo / ".radarhound" / "project.json").read_text(
                encoding="utf-8"))
        self.assertEqual(stored, result)

        small = _make_repo()
        self.addCleanup(shutil.rmtree, str(small), True)
        small_result = discover_mod.scan(small)
        self.assertEqual(small_result["truncated"], {})


class InitCapPrintB9b3bTest(unittest.TestCase):
    def test_init_no_engine_prints_cap(self):
        from radarhound.cli import main

        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        self.addCleanup(os.chdir, Path.cwd())
        _commit_many_features(repo, 205)
        os.chdir(repo)
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["init", "--no-engine"])
        self.assertEqual(code, 0)
        self.assertIn(
            "rh init: scan lists capped at 200: spec_files (205)",
            out.getvalue())
        self.assertIn(
            "config lists hold the first 200 only",
            out.getvalue())


def _fix3_init_with_answer(repo, answer):
    from radarhound import canary as canary_mod
    from radarhound import config as config_mod
    from radarhound import engines as engines_mod
    from radarhound.cli import main

    engine = FakeEngine(responses={"*": answer})
    engines_mod.register("claude", engine)
    cfg = config_mod.default_config()
    (repo / ".radarhound").mkdir(parents=True, exist_ok=True)
    (repo / ".radarhound" / "canary.json").write_text(
        json.dumps({"claude": {
            "cmd_hash": canary_mod.spec_cmd_hash(cfg.engines["claude"]),
            "find": True, "write_blocked": True,
            "shell_blocked": True}}),
        encoding="utf-8")
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(["init"])
    return engine, code, out.getvalue()


class ProfileDomainsFilterFix1B9b3bTest(unittest.TestCase):
    def test_default_repeat_and_bad_items_skipped(self):
        raw = ["security: Is this docs only?", "inventory: Q1?",
               "inventory: Q2?", "money: Q3?", "bad"]
        kept, skipped = project_mod._profile_domains(raw)
        self.assertEqual(kept, ["inventory: Q1?"])
        self.assertEqual(skipped, 4)
        overrides, from_profile_keys = project_mod._discover_overrides(
            {"stack": []}, {"domains": raw}, default_config())
        self.assertEqual(overrides["router_b_domains"], ["inventory: Q1?"])
        self.assertIn("router_b_domains", from_profile_keys)

    def test_seven_new_keys_keep_first_six(self):
        raw = ["d%d: Q?" % index for index in range(1, 8)]
        kept, skipped = project_mod._profile_domains(raw)
        self.assertEqual(kept, ["d%d: Q?" % index for index in range(1, 7)])
        self.assertEqual(skipped, 1)

    def test_non_list_of_strings_gives_empty(self):
        self.assertEqual(project_mod._profile_domains(None), ([], 0))
        self.assertEqual(project_mod._profile_domains("inventory: Q?"), ([], 0))
        self.assertEqual(project_mod._profile_domains(["ok: Q?", 1]), ([], 0))


class InitSkippedDomainsFix1B9b3bTest(unittest.TestCase):
    def setUp(self):
        from radarhound import engines as engines_mod

        self.repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(self.repo), True)
        self.addCleanup(engines_mod.unregister, "claude")
        self.old_cwd = Path.cwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, self.old_cwd)

    def test_first_init_writes_domains_and_reports_skipped(self):
        import tomllib as _tomllib

        answer = "\n".join([
            "Shop app.",
            "",
            "```json",
            json.dumps({"high_risk": [], "spec_globs": [],
                        "domains": ["inventory: Does this change touch "
                                    "stock levels?", "bad"]}),
            "```",
        ])
        _engine, code, stdout = _fix3_init_with_answer(self.repo, answer)
        self.assertEqual(code, 0)
        self.assertIn("rh init: 1 suggested domain(s) skipped", stdout)
        self.assertIn("rh init: router_b_domains (from profile) = ", stdout)
        data = _tomllib.loads(
            (self.repo / ".radarhound" / "config.toml").read_text(
                encoding="utf-8"))
        self.assertEqual(
            data["router_b_domains"],
            ["inventory: Does this change touch stock levels?"])


class ExampleBraceFix1B9b3bTest(unittest.TestCase):
    def test_example_brace_in_question_kept(self):
        task = router_mod.build_classifier_task(
            "S", domains=router_mod.DEFAULT_DOMAINS
            + (("x", "Is {example} here?"),))
        self.assertIn("- x: Is {example} here?", task)


if __name__ == "__main__":
    unittest.main()
