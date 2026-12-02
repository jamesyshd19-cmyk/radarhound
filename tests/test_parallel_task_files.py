"""B10 fix 1: parallel engine calls get unique task files.

At HEAD ``TemplateEngine.build_command`` writes every task to
``<workdir>/.rh/task.md``; parallel verify calls on one workdir
overwrite one shared file, so each engine reads whichever task was
written last.
"""

import json
import re
import shutil
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from radarhound import budget as budget_mod
from radarhound import config as config_mod
from radarhound.engines.template import TemplateEngine
from radarhound.passes import verify as verify_mod


def _workdir(prefix):
    path = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    return path


def _echo_spec():
    code = (
        "import sys, time; time.sleep(0.2); "
        "print(open(sys.argv[1], encoding='utf-8').read())"
    )
    spec = {
        "cmd_tools": [sys.executable, "-c", code, "{task_file}"],
        "cmd_notools": [sys.executable, "-c", code, "{task_file}"],
        "tools": "readonly",
    }
    return spec


def _verdict_spec():
    code = (
        "import sys, json, time; time.sleep(0.2); "
        "text=open(sys.argv[1], encoding='utf-8').read(); "
        "title=text.split(chr(34)+'title'+chr(34))[1].split(chr(34))[1]; "
        "obj={'index':0,'verdict':'CONFIRMED','why':'ok','evidence':[],"
        "'origin':'introduced','stakes':'money','visible':True,"
        "'likelihood':'common','cost':'quick','why_call':title}; "
        "print(json.dumps(obj))"
    )
    spec = {
        "cmd_tools": [sys.executable, "-c", code, "{task_file}"],
        "cmd_notools": [sys.executable, "-c", code, "{task_file}"],
        "tools": "readonly",
    }
    return spec


def _finding(title, chunk=1):
    return {
        "severity": "Major",
        "category": "concurrency",
        "file": "a.py",
        "line_start": 3,
        "line_end": 4,
        "title": title,
        "body": "Something is wrong.",
        "trigger": "Run it twice.",
        "evidence": ["a.py:3"],
        "chunk": chunk,
    }


class UniqueTaskFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b10f1-unique-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_two_build_commands_write_different_files(self):
        engine = TemplateEngine(
            "t", _echo_spec(), timeout_s=60, inline_max_chars=30000)
        argv1, _s1, _e1 = engine.build_command(
            "first task text", self.tmp, "readonly")
        argv2, _s2, _e2 = engine.build_command(
            "second task text", self.tmp, "readonly")
        file1 = Path(argv1[-1])
        file2 = Path(argv2[-1])
        self.assertNotEqual(str(file1), str(file2))
        self.assertTrue(str(file1).startswith(str(self.tmp)))
        self.assertTrue(str(file2).startswith(str(self.tmp)))
        self.assertEqual(file1.read_text(encoding="utf-8"), "first task text")
        self.assertEqual(file2.read_text(encoding="utf-8"), "second task text")
        prompt1 = argv1[-2] if len(argv1) >= 2 else ""
        # tools-on prompt names its own task file; argv holds the prompt
        # plus the task file path (the echo spec passes {task_file}).
        self.assertIn(file1.name, " ".join(argv1))
        self.assertIn(file2.name, " ".join(argv2))
        self.assertNotIn(file2.name, " ".join(argv1))

    def test_explicit_task_name_still_writes_named_file(self):
        engine = TemplateEngine(
            "t", _echo_spec(), timeout_s=60, inline_max_chars=30000)
        argv, _s, _e = engine.build_command(
            "explicit task", self.tmp, "readonly", task_name="x.md")
        self.assertTrue((self.tmp / ".rh" / "x.md").is_file())
        self.assertEqual(
            (self.tmp / ".rh" / "x.md").read_text(encoding="utf-8"),
            "explicit task")
        self.assertIn("x.md", " ".join(argv))


class ParallelEchoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b10f1-parallel-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_parallel_calls_each_read_own_task(self):
        engine = TemplateEngine(
            "t", _echo_spec(), timeout_s=60, inline_max_chars=30000)
        tasks = ["parallel-task-%d-unique" % i for i in range(6)]

        def _call(task):
            return engine.run(task, self.tmp, "readonly")

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_call, tasks))
        for task, result in zip(tasks, results):
            self.assertEqual(result.rc, 0)
            self.assertEqual(result.text, task)


class ParallelVerifyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = _workdir("rh-test-b10f1-verify-")
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_parallel_verify_keeps_own_title(self):
        engine = TemplateEngine(
            "t", _verdict_spec(), timeout_s=60, inline_max_chars=30000)
        cfg = config_mod.default_config()
        cfg.parallel = 3
        titles = ["Alpha defect A", "Beta defect B", "Gamma defect C"]
        findings = [_finding(title) for title in titles]
        budget = budget_mod.Budget(40, 30)
        calls_file = self.tmp / "calls.jsonl"
        kept, refuted, _records = verify_mod.run_verify(
            findings, "deep", engine, "t", cfg, self.tmp,
            budget, calls_file, "r1",
        )
        self.assertEqual(refuted, [])
        self.assertEqual(len(kept), 3)
        by_title = {entry["title"]: entry for entry in kept}
        for title in titles:
            self.assertIn(title, by_title)
            self.assertEqual(by_title[title]["why_call"], title)


if __name__ == "__main__":
    unittest.main()
