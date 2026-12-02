"""B12: the `muse` engine runs Spark through opencode-go.

The `muse` CLI subscription is out of quota until 2026-11-30, so the
shipped `muse` spec now builds the same opencode-go argv as the
`opencode` engine (agent `rhread`, model
`opencode-go/muse-spark-1.3-contributor`, no `--variant` by default).
Every test here is red at c9651a7 (old `muse exec` spec).
"""

import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from radarhound import config as config_mod
from radarhound import review as review_mod
from radarhound.engines.template import (
    HELP_EXTRA,
    SHIPPED_ENGINES,
    TemplateEngine,
    shipped_default,
)
from radarhound.passes import hunt as hunt_mod

NEW_MODEL = "opencode-go/muse-spark-1.3-contributor"


def _workdir(prefix):
    path = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    return path


class MuseOpencodeShapeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b12-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_muse_tools_cmd_is_opencode_run(self):
        engine = TemplateEngine("muse", shipped_default("muse"))
        argv, stdin_text, _env = engine.build_command(
            "do the thing", self.tmp, "readonly", task_name="task.md")
        self.assertEqual(argv[0:2], ["opencode", "run"])
        self.assertIn("--model", argv)
        self.assertEqual(
            argv[argv.index("--model") + 1], NEW_MODEL)
        self.assertIn("--agent", argv)
        self.assertEqual(argv[argv.index("--agent") + 1], "rhread")
        self.assertIsNone(stdin_text)

    def test_muse_notools_cmd_carries_task_file(self):
        engine = TemplateEngine("muse", shipped_default("muse"))
        argv, _stdin, _env = engine.build_command(
            "full task text", self.tmp, "none")
        self.assertEqual(argv[0:2], ["opencode", "run"])
        self.assertIn("-f", argv)
        task_file = Path(argv[argv.index("-f") + 1])
        self.assertTrue(task_file.is_file())
        self.assertEqual(
            task_file.read_text(encoding="utf-8"), "full task text")
        self.assertNotIn("full task text", argv)

    def test_muse_env_is_opencode_readonly_env(self):
        engine = TemplateEngine("muse", shipped_default("muse"))
        _argv, _stdin, env = engine.build_command(
            "t", self.tmp, "readonly")
        self.assertIn("OPENCODE_CONFIG", env)
        self.assertTrue(
            Path(env["OPENCODE_CONFIG"]).is_file(),
            env["OPENCODE_CONFIG"],
        )
        self.assertTrue(
            str(env["OPENCODE_CONFIG"]).endswith(
                "opencode-readonly.json"))
        self.assertTrue(Path(env["XDG_CONFIG_HOME"]).is_dir())
        self.assertEqual(env.get("OPENCODE_DISABLE_CLAUDE_CODE"), "1")

    def test_muse_shipped_effort_empty_drops_variant(self):
        spec = shipped_default("muse")
        self.assertEqual(spec["effort"], "")
        model, effort = hunt_mod.engine_defaults(
            TemplateEngine("muse", spec))
        self.assertEqual(effort, "")
        engine = TemplateEngine("muse", spec)
        argv, _stdin, _env = engine.build_command(
            "t", self.tmp, "readonly")
        self.assertNotIn("--variant", argv)
        argv_no, _s2, _e2 = engine.build_command(
            "t", self.tmp, "none")
        self.assertNotIn("--variant", argv_no)

    def test_muse_explicit_effort_still_renders_variant(self):
        engine = TemplateEngine("muse", shipped_default("muse"))
        argv, _stdin, _env = engine.build_command(
            "t", self.tmp, "readonly", effort="high")
        self.assertIn("--variant", argv)
        self.assertEqual(argv[argv.index("--variant") + 1], "high")

    def test_muse_help_extra_is_run_help(self):
        self.assertEqual(HELP_EXTRA["muse"], [["run", "--help"]])

    def test_muse_spec_lists_are_opencode_copies(self):
        muse = SHIPPED_ENGINES["muse"]
        opencode = SHIPPED_ENGINES["opencode"]
        self.assertEqual(muse["cmd_tools"], opencode["cmd_tools"])
        self.assertEqual(muse["cmd_notools"], opencode["cmd_notools"])
        self.assertEqual(muse["env"], opencode["env"])
        self.assertIsNot(muse["cmd_tools"], opencode["cmd_tools"])
        self.assertIsNot(muse["cmd_notools"], opencode["cmd_notools"])
        self.assertIsNot(muse["env"], opencode["env"])
        self.assertEqual(muse["model"], NEW_MODEL)
        self.assertEqual(muse["tools"], "readonly")
        self.assertEqual(muse["start_gap_seconds"], 20)
        self.assertTrue(muse["experimental"])

    def test_muse_engine_toml_shows_new_model(self):
        block = config_mod._engine_toml("muse", SHIPPED_ENGINES["muse"])
        self.assertIn('model = "%s"' % NEW_MODEL, block)
        self.assertIn('effort = ""', block)

    def test_empty_effort_never_warns(self):
        cfg = config_mod.default_config()
        cfg.engines["muse"]["effort"] = ""
        entries = {"muse": {"effort_names": ["low", "medium", "high"]}}
        err = io.StringIO()
        with redirect_stderr(err):
            review_mod._warn_effort(cfg, entries, "muse")
        self.assertEqual(err.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
