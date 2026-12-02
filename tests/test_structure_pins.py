"""B24: predict the source-text tests a change will break (no model call)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from radarhound import config as config_mod
from radarhound import review as review_mod
from radarhound import structure as structure_mod
from radarhound.scope import ChangedFile, Scope


def _git(repo, *args):
    proc = subprocess.run(
        ["git", *args], cwd=str(repo), capture_output=True,
        text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise AssertionError(
            "git %s failed: %s" % (" ".join(args), proc.stderr))
    return proc.stdout


def _commit(repo, *names):
    _git(repo, "add", *names)
    _git(repo, "commit", "-m", "change %s" % " ".join(names))
    return _git(repo, "rev-parse", "HEAD").strip()


BASE_TEST = (
    'val host = read("src/Foo.kt")\n'
    'assertThat(host).contains("oldName")\n'
    'assertThat(host).doesNotContain("newName")\n'
)


def _make_repo(foo="val x = oldName\n", test=BASE_TEST, extra=None):
    repo = Path(tempfile.mkdtemp(prefix="rh-test-b24-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "Foo.kt").write_text(foo, encoding="utf-8")
    (repo / "tests" / "FooTest.kt").write_text(test, encoding="utf-8")
    names = ["src/Foo.kt", "tests/FooTest.kt"]
    if extra:
        for rel, content in extra.items():
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            names.append(rel)
    base = _commit(repo, *names)
    return repo, base


def _change_foo(repo, content="val x = newName\n"):
    (repo / "src" / "Foo.kt").write_text(content, encoding="utf-8")
    return _commit(repo, "src/Foo.kt")


def _scope(base, head):
    return Scope(
        base_sha=base, head_sha=head, range_from=base,
        files=[ChangedFile(path="src/Foo.kt", added=1, deleted=1,
                            status="M", old_path=None)],
        incremental=False)


def _cfg(**overrides):
    cfg = config_mod.default_config()
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


class StaleTextPinsTest(unittest.TestCase):
    def test_two_stale_pins(self):
        repo, base = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        head = _change_foo(repo)
        findings = structure_mod.stale_text_pins(
            repo, _scope(base, head), _cfg())
        self.assertEqual(len(findings), 2)
        first, second = findings
        self.assertEqual(first["file"], "tests/FooTest.kt")
        self.assertEqual(first["line_start"], 2)
        self.assertEqual(first["line_end"], 2)
        self.assertEqual(first["severity"], "Major")
        self.assertEqual(first["kind"], "test")
        self.assertEqual(first["verdict"], "CONFIRMED")
        self.assertTrue(first["structure_pin"])
        self.assertIn('expects contains "oldName" in Foo.kt',
                      first["title"])
        self.assertEqual(first["trigger"],
                         "The change removed this text from Foo.kt")
        self.assertEqual(first["evidence"],
                         ['assertThat(host).contains("oldName")',
                          "src/Foo.kt"])
        self.assertIn('"oldName"', first["body"])
        self.assertIn("src/Foo.kt", first["body"])
        self.assertEqual(second["file"], "tests/FooTest.kt")
        self.assertEqual(second["line_start"], 3)
        self.assertEqual(second["line_end"], 3)
        self.assertEqual(second["severity"], "Major")
        self.assertEqual(second["kind"], "test")
        self.assertTrue(second["structure_pin"])
        self.assertIn('expects no "newName" in Foo.kt', second["title"])
        self.assertEqual(second["trigger"],
                         "The change added this text to Foo.kt")
        self.assertIn('"newName"', second["body"])
        self.assertIn("src/Foo.kt", second["body"])
        self.assertIsNone(structure_mod.last_cap_note)

    def test_absent_both_ends_and_unnamed_test_give_nothing(self):
        test = BASE_TEST + 'assertThat(host).contains("zzzNeverPresent")\n'
        extra = {"tests/OtherTest.kt":
                 'val host = read("src/Other.kt")\n'
                 'assertThat(host).contains("oldName")\n'}
        repo, base = _make_repo(test=test, extra=extra)
        self.addCleanup(shutil.rmtree, str(repo), True)
        head = _change_foo(repo)
        findings = structure_mod.stale_text_pins(
            repo, _scope(base, head), _cfg())
        self.assertEqual(len(findings), 2)
        for finding in findings:
            self.assertNotIn("zzzNeverPresent", finding["title"])
            self.assertNotEqual(finding["file"], "tests/OtherTest.kt")

    def test_dollar_template_raw_string_and_unescape(self):
        test = (
            'val host = read("src/Foo.kt")\n'
            'assertThat(host).contains("val x = \\"oldName\\"")\n'
            'assertThat(host).contains("hello $name")\n'
            'val s = """x"""; assertThat(host).contains("oldName")\n'
        )
        repo, base = _make_repo(foo='val x = "oldName"\n', test=test)
        self.addCleanup(shutil.rmtree, str(repo), True)
        head = _change_foo(repo, content='val x = "newName"\n')
        findings = structure_mod.stale_text_pins(
            repo, _scope(base, head), _cfg())
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["line_start"], 2)
        self.assertIn('val x = "oldName"', findings[0]["title"])

    def test_cap_zero_gives_no_findings_and_note(self):
        repo, base = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        head = _change_foo(repo)
        findings = structure_mod.stale_text_pins(
            repo, _scope(base, head),
            _cfg(structure_pins_max_files=0))
        self.assertEqual(findings, [])
        self.assertIsNotNone(structure_mod.last_cap_note)
        self.assertIn("structure_pins_max_files=0",
                      structure_mod.last_cap_note)

    def test_flag_off_gives_no_findings(self):
        repo, base = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        head = _change_foo(repo)
        findings = structure_mod.stale_text_pins(
            repo, _scope(base, head), _cfg(structure_pins=False))
        self.assertEqual(findings, [])


class ScoutShowsStructurePinTest(unittest.TestCase):
    def test_scout_shows_structure_pin_finding(self):
        finding = {
            "file": "tests/FooTest.kt",
            "line_start": 2,
            "severity": "Major",
            "kind": "test",
            "verdict": "CONFIRMED",
            "origin": "introduced",
            "stakes": "none",
            "visible": True,
            "title": "Source-text test will fail",
            "structure_pin": True,
        }
        shown, hidden = review_mod.mode_filter([finding], "scout")
        self.assertEqual(shown, [finding])
        self.assertEqual(hidden, [])


class StructurePinsConfigTest(unittest.TestCase):
    def test_defaults(self):
        cfg = config_mod.default_config()
        self.assertTrue(cfg.structure_pins)
        self.assertEqual(cfg.structure_pins_max_files, 300)

    def test_type_map_and_template(self):
        import tomllib

        self.assertEqual(config_mod._KNOWN_TYPES["structure_pins"],
                         "bool")
        self.assertEqual(config_mod._KNOWN_TYPES["structure_pins_max_files"],
                         "int")
        data = tomllib.loads(config_mod.DEFAULT_TOML)
        self.assertTrue(data["structure_pins"])
        self.assertEqual(data["structure_pins_max_files"], 300)

    def test_parses_from_toml(self):
        repo = Path(tempfile.mkdtemp(prefix="rh-test-b24-cfg-")).resolve()
        self.addCleanup(shutil.rmtree, str(repo), True)
        confdir = repo / ".radarhound"
        confdir.mkdir(parents=True, exist_ok=True)
        (confdir / "config.toml").write_text(
            "structure_pins = false\nstructure_pins_max_files = 5\n",
            encoding="utf-8")
        cfg = config_mod.load(repo)
        self.assertFalse(cfg.structure_pins)
        self.assertEqual(cfg.structure_pins_max_files, 5)


if __name__ == "__main__":
    unittest.main()
