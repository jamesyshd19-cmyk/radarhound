"""B9b3a: sibling call searches the repository itself (read-only tools)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from radarhound import budget as budget_mod
from radarhound import config as config_mod
from radarhound.chunking import Chunk
from radarhound.engines import EngineResult
from radarhound.engines.fake import FakeEngine
from radarhound.scope import ChangedFile, Scope


def _scope_for(files):
    return Scope(
        base_sha="b" * 40, head_sha="h" * 40, range_from="b" * 40,
        files=[ChangedFile(path=p, added=5, deleted=0, status="M")
               for p in files],
    )


def _cfg(**overrides):
    cfg = config_mod.default_config()
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


def _question(file="a.py", line=10, q="claim", risk=3, lens="",
              look_at=None, rule=""):
    return {
        "q": q,
        "file": file,
        "line": line,
        "risk": risk,
        "lens": lens,
        "look_at": list(look_at) if look_at is not None else [],
        "rule": rule,
    }


def _qline(**kwargs):
    return json.dumps(_question(**kwargs))


def _guard_line(guard="check lock", file="a.py", line=2,
                action="navigate", grep="navigate\\("):
    return json.dumps({
        "guard": guard,
        "file": file,
        "line": line,
        "action": action,
        "grep": grep,
    })


def _probe_ok_answer():
    return "\n".join([
        json.dumps({"no_defect": True, "why": "x",
                    "evidence": ["a.py:1"]}),
        json.dumps({"done": True, "files_read": 1}),
    ])


def _pass_entry(name, engine):
    from radarhound import canary as canary_mod

    return {
        "engine": name,
        "find": True,
        "write_blocked": True,
        "shell_blocked": True,
        "effort_names": [],
        "seconds": 0.1,
        "help_excerpt": "",
        "ts": "2026-01-01T00:00:00+00:00",
        "cmd_hash": canary_mod.engine_cmd_hash(engine),
    }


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
    repo = Path(tempfile.mkdtemp(prefix="rh-test-b9b3a-")).resolve()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "RH Test")
    _git(repo, "config", "user.email", "rh-test@example.com")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    return repo


def _commit(repo, mapping):
    for rel_path, text in mapping.items():
        target = repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        _git(repo, "add", rel_path)
    _git(repo, "commit", "-m", "add files")
    return _git(repo, "rev-parse", "HEAD").strip()


def _sibling_repo_with_e():
    repo = _make_repo()
    a_py = (
        "def guarded():\n"
        "    if is_locked:\n"
        "        return\n"
        "    navigate(\"x\")\n"
        "\n"
        "\n"
        "def other():\n"
        "    navigate(\"y\")\n"
    )
    b_py = "def f():\n    navigate(\"z\")\n"
    c_py = "def g():\n    navigate(\"w\")\n"
    d_py = "def h():\n    navigate(\"v\")\n"
    t_py = "navigate(\"t\")\n"
    e_py = "def k():\n    return 1\n"
    _commit(repo, {
        "a.py": a_py,
        "b.py": b_py,
        "sub/c.py": c_py,
        "d.py": d_py,
        "tests/test_a.py": t_py,
        "e.py": e_py,
    })
    return repo


class _RcEngine:
    def __init__(self, script, name="fake"):
        self.script = list(script)
        self.calls = []
        self.name = name
        self.spec = {"model": "m-%s" % name, "effort": "e-%s" % name}

    def run(self, task, workdir, tools, model=None, effort=None,
            task_name="task.md"):
        self.calls.append({
            "task": task, "workdir": str(workdir), "tools": tools,
            "model": model, "effort": effort, "task_name": task_name,
        })
        if self.script:
            text, rc = self.script.pop(0)
        else:
            text, rc = ("", 0)
        if isinstance(text, Exception):
            raise text
        return EngineResult(text=text, seconds=0.01, rc=rc, stderr_tail="")


def _ask_text_with_guard():
    return "\n".join([
        _qline(file="a.py", line=10, q="ask claim"),
        _guard_line(guard="check lock", file="a.py", line=2,
                    action="navigate", grep="navigate\\("),
        json.dumps({"done": True}),
    ])


class SiblingToolsOnB9b3aTest(unittest.TestCase):
    def setUp(self):
        self.repo = _sibling_repo_with_e()
        self.addCleanup(shutil.rmtree, str(self.repo), True)
        self.tmp = Path(tempfile.mkdtemp(prefix="rh-test-b9b3a-run-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def _run(self, sibling_text, sibling_readonly=True,
               sibling_max_claims=None):
        from radarhound.passes import questions as qmod

        scope = _scope_for(["a.py", "b.py"])
        cfg = _cfg(questions_per_mr=15, questions_per_chunk=6,
                   questions_per_file=3, parallel=1)
        if sibling_max_claims is not None:
            cfg.sibling_max_claims = sibling_max_claims
        chunks = [Chunk(files=["a.py", "b.py"], diff_lines=5)]
        diffs = {"a.py": "diff a", "b.py": "diff b"}
        kwargs = {
            "ask_engine": ("ask", _RcEngine(
                [(_ask_text_with_guard(), 0), (sibling_text, 0)],
                name="ask")),
        }
        ask_fake = kwargs["ask_engine"][1]
        probe_fake = _RcEngine([(_probe_ok_answer(), 0)] * 30, name="hunt")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            if sibling_readonly:
                findings, records, questions, probes = qmod.run_questions(
                    chunks, diffs, scope, probe_fake, "hunt", cfg,
                    str(self.repo), budget_mod.Budget(40, 30),
                    self.tmp / "c.jsonl", "r1", root=None,
                    raw_dir=str(self.tmp / "raw"),
                    ask_engine=("ask", ask_fake),
                    triage_engine=None, sibling_readonly=True)
            else:
                findings, records, questions, probes = qmod.run_questions(
                    chunks, diffs, scope, probe_fake, "hunt", cfg,
                    str(self.repo), budget_mod.Budget(40, 30),
                    self.tmp / "c.jsonl", "r1", root=None,
                    raw_dir=str(self.tmp / "raw"),
                    ask_engine=("ask", ask_fake),
                    triage_engine=None)
        return {"findings": findings, "records": records,
                "questions": questions, "probes": probes,
                "ask": ask_fake, "stderr": err.getvalue()}

    def test_readonly_keeps_extra_claim(self):
        sibling = "\n".join([
            _qline(file="e.py", line=2, q="extra claim"),
            json.dumps({"done": True}),
        ])
        out = self._run(sibling, sibling_readonly=True)
        sibling_calls = [c for c in out["ask"].calls
                         if c["task_name"] == "sibling-1.md"]
        self.assertEqual(len(sibling_calls), 1)
        self.assertEqual(sibling_calls[0]["tools"], "readonly")
        self.assertIn("You have read-only tools.", sibling_calls[0]["task"])
        self.assertNotIn("You have no tools", sibling_calls[0]["task"])
        self.assertIn("at most 12 lines", sibling_calls[0]["task"])
        raw_calls = (self.tmp / "c.jsonl").read_text(
            encoding="utf-8").splitlines()
        sib_lines = [json.loads(line) for line in raw_calls
                     if line.strip() and json.loads(line).get("stage") == "sibling"]
        self.assertEqual(len(sib_lines), 1)
        self.assertEqual(sib_lines[0].get("tools"), "readonly")
        recs = [r for r in out["records"] if r.get("stage") == "sibling"]
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].get("tools"), "readonly")
        got = [q for q in out["questions"] if q.get("q") == "extra claim"]
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["file"], "e.py")

    def test_default_tools_off_drops_extra_claim(self):
        sibling = "\n".join([
            _qline(file="e.py", line=2, q="extra claim"),
            json.dumps({"done": True}),
        ])
        out = self._run(sibling, sibling_readonly=False)
        sibling_calls = [c for c in out["ask"].calls
                         if c["task_name"] == "sibling-1.md"]
        self.assertEqual(len(sibling_calls), 1)
        self.assertEqual(sibling_calls[0]["tools"], "none")
        self.assertIn("You have no tools: work from the code shown.",
                      sibling_calls[0]["task"])
        got = [q for q in out["questions"] if q.get("q") == "extra claim"]
        self.assertEqual(got, [])

    def _cap_sibling_text(self):
        paths = ["a.py", "b.py", "d.py", "sub/c.py", "e.py",
                 "a.py", "b.py", "d.py"]
        lines = [_qline(file=path, line=n + 1, q="cap claim %d" % (n + 1))
                 for n, path in enumerate(paths)]
        lines.append(json.dumps({"done": True}))
        return "\n".join(lines)

    def test_cap_favors_config_when_larger(self):
        out = self._run(self._cap_sibling_text(), sibling_readonly=True,
                        sibling_max_claims=6)
        sibling_calls = [c for c in out["ask"].calls
                         if c["task_name"] == "sibling-1.md"]
        self.assertEqual(len(sibling_calls), 1)
        self.assertIn("at most 6 lines", sibling_calls[0]["task"])
        got = [q for q in out["questions"]
               if q.get("source") == "sibling"]
        self.assertEqual([q["q"] for q in got],
                         ["cap claim %d" % n for n in range(1, 7)])

    def test_cap_favors_sites_when_larger(self):
        out = self._run(self._cap_sibling_text(), sibling_readonly=True,
                        sibling_max_claims=2)
        sibling_calls = [c for c in out["ask"].calls
                         if c["task_name"] == "sibling-1.md"]
        self.assertEqual(len(sibling_calls), 1)
        self.assertIn("at most 4 lines", sibling_calls[0]["task"])
        got = [q for q in out["questions"]
               if q.get("source") == "sibling"]
        self.assertEqual([q["q"] for q in got],
                         ["cap claim %d" % n for n in range(1, 5)])


class BuildSiblingTaskToolsB9b3aTest(unittest.TestCase):
    def test_tools_off_matches_old_prefix(self):
        from radarhound.passes import questions as qmod

        prefix_text = qmod.load_sibling_prefix()
        self.assertEqual(prefix_text.count("{tools_line}"), 1)
        guard = {"guard": "check lock", "file": "a.py", "line": 2,
                 "action": "navigate", "grep": "navigate\\("}
        sites = [{"path": "b.py", "line": 2,
                  "text": "2| navigate(\"z\")"}]
        task = qmod.build_sibling_task(
            guard, "1| def f():", "diff a", sites, tools_on=False)
        old_sentence = "You have no tools: work from the code shown."
        expected_prefix = str(prefix_text).replace("{tools_line}", old_sentence)
        self.assertNotIn("{tools_line}", task)
        self.assertIn(old_sentence, task)
        self.assertTrue(task.startswith(expected_prefix.rstrip()))

    def test_tools_on_contract_and_prompt(self):
        from radarhound.passes import questions as qmod

        guard = {"guard": "check lock", "file": "a.py", "line": 2,
                 "action": "navigate", "grep": "navigate\\("}
        sites = [{"path": "b.py", "line": 2,
                  "text": "2| navigate(\"z\")"}]
        task = qmod.build_sibling_task(
            guard, "1| def f():", "diff a", sites, tools_on=True,
            max_claims=12)
        self.assertIn("You have read-only tools.", task)
        self.assertNotIn("You have no tools", task)
        self.assertIn("at most 12 lines", task)
        self.assertIn(
            "or the repository path of another action of the same kind you found",
            task)


class SiblingReadonlyGateB9b3aTest(unittest.TestCase):
    def test_same_engine_returns_true(self):
        from radarhound.review import _sibling_readonly

        cfg = _cfg()
        self.assertTrue(_sibling_readonly(cfg, {}, "fake", FakeEngine(), "fake"))

    def test_find_false_returns_false_with_stderr(self):
        from radarhound.review import _sibling_readonly

        cfg = _cfg()
        ask2 = FakeEngine()
        entry = _pass_entry("ask2", ask2)
        entry["find"] = False
        entries = {"ask2": entry}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            ok = _sibling_readonly(cfg, entries, "ask2", ask2, "fake")
        self.assertFalse(ok)
        self.assertIn("sibling search runs without tools", err.getvalue())

    def test_find_true_returns_true(self):
        from radarhound.review import _sibling_readonly

        cfg = _cfg()
        ask2 = FakeEngine()
        entries = {"ask2": _pass_entry("ask2", ask2)}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            ok = _sibling_readonly(cfg, entries, "ask2", ask2, "fake")
        self.assertTrue(ok)


class SiblingGlobsB9b3aTest(unittest.TestCase):
    def test_code_globs_hold_rb_rs(self):
        from radarhound import related as related_mod

        self.assertIn("*.rb", related_mod.CODE_GLOBS)
        self.assertIn("*.rs", related_mod.CODE_GLOBS)

    def test_rb_sites_found(self):
        from radarhound.passes import questions as qmod

        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        a_rb = ("def guarded():\n"
                "    if is_locked:\n"
                "        return\n"
                "    navigate(\"x\")\n")
        b_rb = "def f():\n    navigate(\"z\")\n"
        _commit(repo, {"a.rb": a_rb, "b.rb": b_rb})
        cfg = _cfg()
        guard = {"guard": "g", "file": "a.rb", "line": 2,
                 "action": "navigate", "grep": "navigate\\("}
        guarded, sites, error = qmod.find_sibling_sites(
            str(repo), guard, cfg, {"a.rb"}, 12, 40000)
        self.assertIsNone(error)
        self.assertEqual([s["path"] for s in sites], ["b.rb"])


class SiblingStartPatternB9b3aTest(unittest.TestCase):
    def test_start_pattern_jsx_and_rb(self):
        from radarhound import related as related_mod

        self.assertIsNotNone(related_mod._start_pattern(".jsx"))
        self.assertIsNone(related_mod._start_pattern(".rb"))


class SiblingConfigB9b3aTest(unittest.TestCase):
    def test_defaults_and_toml(self):
        cfg = config_mod.default_config()
        self.assertEqual(cfg.sibling_max_claims, 12)
        root = Path(tempfile.mkdtemp(prefix="rh-test-b9b3a-cfg-")).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        conf_dir = root / ".radarhound"
        conf_dir.mkdir(parents=True, exist_ok=True)
        (conf_dir / "config.toml").write_text(
            "sibling_max_claims = 5\n", encoding="utf-8")
        loaded = config_mod.load(root)
        self.assertEqual(loaded.sibling_max_claims, 5)
        self.assertIsInstance(loaded.sibling_max_claims, int)


class SiblingReviewWiringB9b3aTest(unittest.TestCase):
    def _run_case(self, ask2_find, sibling_step=True):
        from radarhound import engines as engines_mod
        from radarhound.cli import main
        from radarhound.review import run_review

        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        _commit(repo, {"b.py": "def f():\n    navigate(\"z\")\n"})
        old_cwd = Path.cwd()
        os.chdir(repo)
        self.addCleanup(os.chdir, old_cwd)
        _git(repo, "checkout", "-b", "feat")
        a_py = (
            "def guarded():\n"
            "    if is_locked:\n"
            "        return\n"
            "    navigate(\"x\")\n"
            "\n"
            "\n"
            "def other():\n"
            "    navigate(\"y\")\n"
        )
        _commit(repo, {"a.py": a_py})
        ask_answer = "\n".join([
            _qline(file="a.py", line=10, q="ask claim"),
            _guard_line(guard="check lock", file="a.py", line=2,
                        action="navigate", grep="navigate\\("),
            json.dumps({"done": True}),
        ])
        probe_ok = _probe_ok_answer()

        def fake_respond(task, workdir, tools, model, effort):
            if task.startswith("## Findings under review"):
                return ""
            if "The claim to check" in task:
                return probe_ok
            return ""

        def ask2_respond(task, workdir, tools, model, effort):
            if task.startswith("## Findings under review"):
                return ""
            if "checkable claim" in task:
                return ask_answer
            if task.startswith("You are checking one guard"):
                return json.dumps({"done": True})
            return ""

        fake = FakeEngine(responses=fake_respond)
        ask2 = FakeEngine(responses=ask2_respond)
        tri = FakeEngine(responses={"*": json.dumps({"ids": [1]})})
        engines_mod.register("fake", fake)
        self.addCleanup(engines_mod.unregister, "fake")
        engines_mod.register("ask2", ask2)
        self.addCleanup(engines_mod.unregister, "ask2")
        engines_mod.register("tri", tri)
        self.addCleanup(engines_mod.unregister, "tri")
        self.assertEqual(main(["init"]), 0)
        (repo / ".radarhound" / "config.toml").write_text(
            ('hunt_engines = ["fake"]\nverify_engine = "fake"\n'
            'hunt_mode = "questions"\nask_engine = "ask2"\n'
            'sibling_step = %s\ntriage_engine = "tri"\n'
            % ("true" if sibling_step else "false",))
            + 'questions_per_mr = 1\n',
            encoding="utf-8")
        ask2_entry = _pass_entry("ask2", ask2)
        ask2_entry["find"] = bool(ask2_find)
        (repo / ".radarhound" / "canary.json").write_text(
            json.dumps({"fake": _pass_entry("fake", fake),
                        "tri": _pass_entry("tri", tri),
                        "ask2": ask2_entry}),
            encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            info = run_review(
                repo=repo,
                engines={"fake": fake, "ask2": ask2, "tri": tri})
        sibling_calls = [c for c in ask2.calls
                         if c["task"].startswith("You are checking one guard")]
        return info, ask2, sibling_calls, err.getvalue()

    def test_find_true_uses_readonly(self):
        _info, _ask2, sibling_calls, _err = self._run_case(True)
        self.assertEqual(len(sibling_calls), 1)
        self.assertEqual(sibling_calls[0]["tools"], "readonly")

    def test_find_false_uses_none(self):
        _info, _ask2, sibling_calls, err = self._run_case(False)
        self.assertEqual(len(sibling_calls), 1)
        self.assertEqual(sibling_calls[0]["tools"], "none")
        self.assertIn("sibling search runs without tools", err)

    def test_sibling_step_off_skips_sibling_check(self):
        _info, ask2, sibling_calls, err = self._run_case(
            False, sibling_step=False)
        self.assertNotIn("sibling search runs without tools", err)
        self.assertEqual(
            [c for c in ask2.calls
             if c["task"].startswith("You are checking one guard")],
            [])


class SiblingEvalWiringB9b3aTest(unittest.TestCase):
    def _run_case(self, ask2_find):
        from radarhound.review import run_eval_review

        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        base = _commit(repo, {"b.py": "def f():\n    navigate(\"z\")\n"})
        a_py = (
            "def guarded():\n"
            "    if is_locked:\n"
            "        return\n"
            "    navigate(\"x\")\n"
            "\n"
            "\n"
            "def other():\n"
            "    navigate(\"y\")\n"
        )
        head = _commit(repo, {"a.py": a_py})
        ask_answer = "\n".join([
            _qline(file="a.py", line=10, q="ask claim"),
            _guard_line(guard="check lock", file="a.py", line=2,
                        action="navigate", grep="navigate\\("),
            json.dumps({"done": True}),
        ])
        probe_ok = _probe_ok_answer()

        def fake_respond(task, workdir, tools, model, effort):
            if task.startswith("## Findings under review"):
                return ""
            if "The claim to check" in task:
                return probe_ok
            return ""

        def ask2_respond(task, workdir, tools, model, effort):
            if task.startswith("## Findings under review"):
                return ""
            if "checkable claim" in task:
                return ask_answer
            if task.startswith("You are checking one guard"):
                return json.dumps({"done": True})
            return ""

        fake = FakeEngine(responses=fake_respond)
        ask2 = FakeEngine(responses=ask2_respond)
        tri = FakeEngine(responses={"*": json.dumps({"ids": [1]})})
        (repo / ".radarhound").mkdir(parents=True, exist_ok=True)
        ask2_entry = _pass_entry("ask2", ask2)
        ask2_entry["find"] = bool(ask2_find)
        (repo / ".radarhound" / "canary.json").write_text(
            json.dumps({"fake": _pass_entry("fake", fake),
                        "tri": _pass_entry("tri", tri),
                        "ask2": ask2_entry}),
            encoding="utf-8")
        cfg = config_mod.default_config()
        cfg.hunt_engines = ["fake"]
        cfg.verify_engine = "fake"
        cfg.hunt_mode = "questions"
        cfg.ask_engine = "ask2"
        cfg.sibling_step = True
        cfg.triage_engine = "tri"
        cfg.questions_per_mr = 1
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            run_eval_review(str(repo), base, head, cfg,
                            engines={"fake": fake, "ask2": ask2, "tri": tri},
                            memory_lessons=[], review_id="eval-sib")
        sibling_calls = [c for c in ask2.calls
                         if c["task"].startswith("You are checking one guard")]
        return sibling_calls, err.getvalue()

    def test_eval_find_true_uses_readonly(self):
        sibling_calls, _err = self._run_case(True)
        self.assertEqual(len(sibling_calls), 1)
        self.assertEqual(sibling_calls[0]["tools"], "readonly")

    def test_eval_find_false_uses_none(self):
        sibling_calls, err = self._run_case(False)
        self.assertEqual(len(sibling_calls), 1)
        self.assertEqual(sibling_calls[0]["tools"], "none")
        self.assertIn("sibling search runs without tools", err)


class SnapshotFilesQuotepathB9b3aTest(unittest.TestCase):
    def test_non_ascii_path_unquoted(self):
        from radarhound.passes import hunt as hunt_mod

        repo = _make_repo()
        self.addCleanup(shutil.rmtree, str(repo), True)
        _commit(repo, {"caf\u00e9.py": "x = 1\n", "a.py": "y = 2\n"})
        files = hunt_mod.snapshot_files(repo)
        self.assertIn("caf\u00e9.py", files)
        for entry in files:
            self.assertNotIn('"', entry)
            self.assertNotIn("\\", entry)


if __name__ == "__main__":
    unittest.main()
