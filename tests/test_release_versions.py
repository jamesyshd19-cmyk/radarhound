"""The Python package, its metadata and the npm launcher share one version."""

import json
import tomllib
import unittest
from pathlib import Path

import radarhound

ROOT = Path(__file__).resolve().parent.parent


class ReleaseVersionsTest(unittest.TestCase):
    def test_one_version_everywhere(self):
        with open(ROOT / "pyproject.toml", "rb") as handle:
            project = tomllib.load(handle)["project"]
        npm = json.loads((ROOT / "npm" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(project["version"], radarhound.__version__)
        self.assertEqual(npm["version"], project["version"])
        self.assertEqual(npm["name"], project["name"])

    def test_changelog_has_an_entry_for_this_version(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        version = radarhound.__version__
        self.assertIn("\n## [%s] - " % version, text,
                      "add a CHANGELOG.md entry for %s before releasing" % version)
        self.assertIn("\n[%s]: " % version, text)

    def test_release_notes_are_the_changelog_section(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "release_notes", ROOT / "scripts" / "release_notes.py")
        notes_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(notes_mod)
        text = (
            "# Changelog\n\n## Unreleased\n\n- next\n\n"
            "## [0.2.0] - 2026-01-02\n\n### Fixed\n\n- b\n  [x](y) wrapped\n\n"
            "## [0.1.0] - 2026-01-01\n\n- first\n\n"
            "[0.2.0]: https://example.com/a\n[0.1.0]: https://example.com/b\n")
        self.assertEqual(notes_mod.section(text, "v0.2.0"),
                         "### Fixed\n\n- b\n  [x](y) wrapped\n")
        self.assertEqual(notes_mod.section(text, "0.1.0"), "- first\n")
        self.assertIsNone(notes_mod.section(text, "0.3.0"))
        # The real changelog has notes for the current version.
        real = notes_mod.section(
            (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
            radarhound.__version__)
        self.assertTrue(real and real.strip())
        self.assertNotIn("## [", real)

    def test_one_repository_everywhere(self):
        # npm refuses a publish with provenance when package.json names a
        # repository other than the one the workflow runs in, and every
        # link should point at the repository's current home.
        with open(ROOT / "pyproject.toml", "rb") as handle:
            urls = tomllib.load(handle)["project"]["urls"]
        repo = urls["Repository"].rstrip("/")
        self.assertRegex(repo, r"^https://github\.com/[\w.-]+/radarhound$")
        npm = json.loads((ROOT / "npm" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(npm["repository"]["url"], "git+%s.git" % repo)
        self.assertEqual(npm["homepage"], repo)
        self.assertEqual(npm["bugs"]["url"], repo + "/issues")
        owner_links = __import__("re").compile(
            r"https://github\.com/([\w.-]+)/radarhound\b")
        for path in ["README.md", "CONTRIBUTING.md", "ROADMAP.md",
                     "CHANGELOG.md", "npm/README.md", "radarhound/github.py",
                     "radarhound/setup.py"]:
            text = (ROOT / path).read_text(encoding="utf-8")
            for match in owner_links.finditer(text):
                self.assertEqual(match.group(0), repo, path)

    def test_npm_launcher_names_both_commands(self):
        npm = json.loads((ROOT / "npm" / "package.json").read_text(encoding="utf-8"))
        with open(ROOT / "pyproject.toml", "rb") as handle:
            scripts = tomllib.load(handle)["project"]["scripts"]
        self.assertEqual(sorted(npm["bin"]), sorted(scripts))
        for target in npm["bin"].values():
            self.assertTrue((ROOT / "npm" / target).is_file(), target)

    def test_npm_license_is_the_project_license(self):
        self.assertEqual(
            (ROOT / "npm" / "LICENSE").read_text(encoding="utf-8").split(),
            (ROOT / "LICENSE").read_text(encoding="utf-8").split(),
        )


if __name__ == "__main__":
    unittest.main()
